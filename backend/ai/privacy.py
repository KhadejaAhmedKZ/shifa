"""Send AI providers as few direct identifiers as possible (security plan item 20).

Before any text leaves for Claude or Gemini, names of the people involved,
email addresses, phone numbers and ID numbers (Emirates ID, record numbers)
are swapped for placeholders like ``[PERSON_1]``, ``[EMAIL_1]``. The reply is
restored before anyone sees it. One mapping is kept per request, so the same
person keeps the same placeholder across every call in a care-agent run.

Who counts as "the people involved" is set once per request by the access
guard (``set_scope``): the caller, the patients the request touches, the
patients a carer or doctor may see, and those patients' carers and doctors.
"""
from __future__ import annotations

import contextvars
import re
from dataclasses import dataclass, field

PLACEHOLDER_NOTE = (
    "\n\nPrivacy: names and contact details are replaced by placeholders such as [PERSON_1], "
    "[PERSON_1_FIRST], [EMAIL_1] or [PHONE_1]. Use them exactly as written; never guess the real values."
)

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_EMIRATES_ID = re.compile(r"\b784[-\s]?\d{4}[-\s]?\d{7}[-\s]?\d\b")
_PHONE = re.compile(r"(?<![\w-])(?:(?:\+|00)\d{1,3}[\s-]?)?(?:\(?0?5\d\)?|\(?0?[1-9]\)?)?[\s-]?\d{3}[\s-]?\d{4}(?![\w-])")
_LONG_NUMBER = re.compile(r"(?<![\w.-])\d{9,}(?![\w.-])")
_TOKEN = re.compile(r"\[?\b((?:PERSON_\d+(?:_FIRST|_LAST)?)|EMAIL_\d+|PHONE_\d+|ID_\d+)\b\]?")


@dataclass
class Redactor:
    people: list[str] = field(default_factory=list)
    to_token: dict[str, str] = field(default_factory=dict)
    to_value: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    _names: list[tuple[re.Pattern, str]] | None = None

    def _token(self, kind: str, value: str, token: str | None = None) -> str:
        if value in self.to_token:
            return self.to_token[value]
        if token is None:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            token = f"{kind}_{self.counts[kind]}"
        self.to_token[value] = token
        self.to_value.setdefault(token, value)
        return token

    def _name_patterns(self) -> list[tuple[re.Pattern, str]]:
        if self._names is None:
            pairs: list[tuple[str, str]] = []
            for full in dict.fromkeys(p.strip() for p in self.people if p and p.strip()):
                parts = [w for w in re.split(r"\s+", full) if len(w.strip(".")) >= 3 and w.lower() not in ("dr.", "dr")]
                person = self._token("PERSON", full)
                pairs.append((full, person))
                if parts:
                    pairs.append((parts[0], self._token("PERSON", parts[0], f"{person}_FIRST")))
                if len(parts) > 1:
                    pairs.append((parts[-1], self._token("PERSON", parts[-1], f"{person}_LAST")))
            pairs.sort(key=lambda p: len(p[0]), reverse=True)  # full names before first names
            self._names = [(re.compile(rf"(?<!\w){re.escape(v)}(?!\w)"), t) for v, t in pairs]
        return self._names

    def mask(self, text: str) -> str:
        if not text:
            return text
        text = _EMAIL.sub(lambda m: f"[{self._token('EMAIL', m.group(0))}]", text)
        text = _EMIRATES_ID.sub(lambda m: f"[{self._token('ID', m.group(0))}]", text)
        text = _PHONE.sub(lambda m: f"[{self._token('PHONE', m.group(0))}]"
                          if sum(c.isdigit() for c in m.group(0)) >= 9 else m.group(0), text)
        text = _LONG_NUMBER.sub(lambda m: f"[{self._token('ID', m.group(0))}]", text)
        for rx, token in self._name_patterns():
            text = rx.sub(f"[{token}]", text)
        return text

    def unmask(self, text: str) -> str:
        if not text:
            return text
        return _TOKEN.sub(lambda m: self.to_value.get(m.group(1), m.group(0)), text)

    def mask_obj(self, obj):
        """Mask every string inside lists/dicts (tool results, JSON payloads)."""
        if isinstance(obj, str):
            return self.mask(obj)
        if isinstance(obj, list):
            return [self.mask_obj(x) for x in obj]
        if isinstance(obj, dict):
            return {k: (v if k in ("type", "source", "tool_use_id", "id") else self.mask_obj(v)) for k, v in obj.items()}
        return obj

    def unmask_obj(self, obj):
        if isinstance(obj, str):
            return self.unmask(obj)
        if isinstance(obj, list):
            return [self.unmask_obj(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.unmask_obj(v) for k, v in obj.items()}
        return obj


_scope: contextvars.ContextVar[tuple[int | None, frozenset] | None] = contextvars.ContextVar("ai_scope", default=None)
_active: contextvars.ContextVar[Redactor | None] = contextvars.ContextVar("ai_redactor", default=None)
_extra: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar("ai_extra_people", default=())


def set_scope(caller_id: int | None, patient_ids) -> None:
    """Called by the access guard: whose names this request may mention."""
    _scope.set((caller_id, frozenset(patient_ids or ())))
    _active.set(None)


def add_people(*names: str) -> None:
    """Background jobs (no request): name the people their prompts may mention."""
    _extra.set(tuple(_extra.get()) + tuple(n for n in names if n))
    _active.set(None)


def people_for(db, caller_id: int | None, patient_ids) -> list[str]:
    from sqlalchemy import select

    from backend.models import CareAssignment, CareLink, User, UserRole

    ids = set(patient_ids or ())
    caller = db.get(User, caller_id) if caller_id else None
    if caller is not None:
        if caller.role == UserRole.provider:
            from backend.services import care_team

            ids |= care_team.visible_patient_ids(db, caller.id)
        elif caller.role == UserRole.caregiver:
            ids |= set(db.scalars(select(CareLink.patient_id).where(CareLink.caregiver_id == caller.id)))
        else:
            ids.add(caller.id)
    related = set(ids)
    if ids:
        related |= set(db.scalars(select(CareLink.caregiver_id).where(CareLink.patient_id.in_(ids))))
        related |= set(db.scalars(select(CareAssignment.provider_id).where(CareAssignment.patient_id.in_(ids))))
    if caller is not None:
        related.add(caller.id)
    if not related:
        return []
    return [u.name for u in db.scalars(select(User).where(User.id.in_(related))) if u.name]


def current() -> Redactor:
    """The redactor for this request (created on first use)."""
    red = _active.get()
    if red is None:
        names = list(_extra.get())
        scope = _scope.get()
        if scope is not None:
            from backend.database import SessionLocal

            db = SessionLocal()
            try:
                names += people_for(db, scope[0], scope[1])
            finally:
                db.close()
        red = Redactor(people=names)
        _active.set(red)
    return red
