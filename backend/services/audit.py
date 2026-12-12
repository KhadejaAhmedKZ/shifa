"""Append-only audit log (security plan item 25).

Records sign-ins, failures, MFA changes, record views by carers and doctors,
exports, deletions and break-glass use. Only event names, numeric IDs, an
outcome and a short machine-readable detail are stored: never health details,
names or text the user typed. The database refuses UPDATE and DELETE on the
table (triggers), and the app refuses them too (ORM guard).
"""
from __future__ import annotations

import hashlib
import logging
import re

from sqlalchemy import DDL, event
from sqlalchemy.orm import Session

from backend.models import AuditEvent

logger = logging.getLogger("sanadi.audit")
EVENTS = {
    "signin.success", "signin.failure", "signin.locked", "mfa.failure",
    "mfa.enabled", "mfa.disabled", "mfa.recovery_codes",
    "password.changed", "password.reset",
    "record.view", "data.export", "account.deleted",
    "breakglass.opened", "breakglass.ended",
}
_SAFE_DETAIL = re.compile(r"[^a-z0-9_.:/ {}=-]")


class AppendOnly(Exception):
    pass


def email_ref(email: str) -> str:
    """A short, non-reversible tag to link failures for one email without storing it."""
    return "email:" + hashlib.sha256(email.lower().encode()).hexdigest()[:12]


def record(db: Session, name: str, actor_id=None, subject_id=None, outcome="ok", detail="") -> None:
    if name not in EVENTS:
        raise ValueError(f"unknown audit event {name}")
    detail = _SAFE_DETAIL.sub("", str(detail).lower())[:200]
    db.add(AuditEvent(event=name, actor_id=actor_id, subject_id=subject_id, outcome=outcome, detail=detail))


# --- append-only, enforced twice -------------------------------------------
@event.listens_for(AuditEvent, "before_update")
def _no_update(*_):
    raise AppendOnly("The audit log cannot be changed.")


@event.listens_for(AuditEvent, "before_delete")
def _no_delete(*_):
    raise AppendOnly("The audit log cannot be deleted from the app.")


@event.listens_for(Session, "do_orm_execute")
def _no_bulk(state):
    if (state.is_update or state.is_delete) and any(
            getattr(m, "class_", None) is AuditEvent for m in state.all_mappers):
        raise AppendOnly("The audit log is append-only.")


_t = AuditEvent.__table__
for op in ("UPDATE", "DELETE"):
    event.listen(_t, "after_create", DDL(
        f"CREATE TRIGGER IF NOT EXISTS audit_no_{op.lower()} BEFORE {op} ON audit_events "
        "BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;").execute_if(dialect="sqlite"))
event.listen(_t, "after_create", DDL(
    "CREATE OR REPLACE FUNCTION audit_append_only() RETURNS trigger AS $$ BEGIN "
    "RAISE EXCEPTION 'audit log is append-only'; END; $$ LANGUAGE plpgsql; "
    "CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE ON audit_events "
    "FOR EACH ROW EXECUTE FUNCTION audit_append_only();").execute_if(dialect="postgresql"))
