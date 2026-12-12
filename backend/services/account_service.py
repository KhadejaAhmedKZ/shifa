"""Consent, "download my data" and "delete my account" (security plan item 22).

Export and deletion use the same list of rows: everything that points at the
person (their records, and records hanging off those, such as dose logs under
a medicine). So a download shows exactly what deleting the account removes.

* Patients: every row about them is deleted, then the account itself.
* Primary Carers: their links, invites, messages and sign-in data are deleted
  and the account is anonymised. Urgent reviews they raised stay in the
  patient's record (without their name), because the patient's care history
  needs them.
* Doctors: closed by the clinic (their notes belong to patients' records).
"""
from __future__ import annotations

import secrets
from datetime import date, datetime

from sqlalchemy import delete, select, update

from backend.database import Base
from backend.models import Consent, LoginThrottle, User, UserRole

CONSENT_VERSION = "2026-12"
AI_PROVIDERS = "Anthropic (Claude), Google (Gemini), Rouast Labs (VitalLens camera vitals)"

# Who a row belongs to: these columns point at the owner.
_PATIENT_OWNER_COLS = {"patient_id", "user_id", "recipient_id"}
_CARER_OWNER_COLS = {"caregiver_id", "user_id", "recipient_id"}
# Never exported: password hashes, two-step secrets, token hashes.
_SECRET_COLS = {"hashed_password", "secret", "code_hash", "token_hash", "refresh_hash", "prev_hash"}
_NOT_EXPORTED = {"user_mfa", "mfa_recovery_codes", "password_resets", "login_throttle"}


def record_consent(db, user_id: int) -> Consent:
    row = Consent(user_id=user_id, version=CONSENT_VERSION, ai_providers=AI_PROVIDERS)
    db.add(row)
    return row


def _user_fk_cols(table):
    return [c for c in table.columns for fk in c.foreign_keys if fk.column.table.name == "users"]


def owned_rows(db, user_id: int, owner_cols: set[str]) -> dict:
    """table → set of primary keys belonging to this person, children included."""
    tables = [t for t in Base.metadata.sorted_tables if t.name != "users"]
    found: dict = {t: set() for t in tables}
    for t in tables:
        pk = list(t.primary_key.columns)[0]
        for col in _user_fk_cols(t):
            if col.name in owner_cols:
                found[t] |= set(db.execute(select(pk).where(col == user_id)).scalars())
    changed = True
    while changed:  # follow foreign keys to rows that hang off those rows
        changed = False
        for t in tables:
            pk = list(t.primary_key.columns)[0]
            for col in t.columns:
                for fk in col.foreign_keys:
                    parent = fk.column.table
                    if parent.name == "users" or not found.get(parent):
                        continue
                    ids = set(db.execute(select(pk).where(col.in_(found[parent]))).scalars()) - found[t]
                    if ids:
                        found[t] |= ids
                        changed = True
    return {t: ids for t, ids in found.items() if ids}


def _plain(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "value"):  # enums
        return value.value
    return value


def _owner_cols(user) -> set[str]:
    return _PATIENT_OWNER_COLS if user.role == UserRole.patient else _CARER_OWNER_COLS


def export_data(db, user: User) -> dict:
    """Everything stored about this person, readable (decrypted), no secrets."""
    classes = {m.local_table.name: m.class_ for m in Base.registry.mappers}
    out = {"exported_at": datetime.utcnow().isoformat() + "Z",
           "account": {c.name: _plain(getattr(user, c.name)) for c in User.__table__.columns
                       if c.name not in _SECRET_COLS}}
    for table, ids in sorted(owned_rows(db, user.id, _owner_cols(user)).items(), key=lambda x: x[0].name):
        if table.name in _NOT_EXPORTED:
            continue
        cls = classes[table.name]
        pk = list(table.primary_key.columns)[0]
        rows = db.scalars(select(cls).where(getattr(cls, pk.name).in_(ids))).all()
        out[table.name] = [{c.name: _plain(getattr(r, c.name)) for c in table.columns if c.name not in _SECRET_COLS}
                           for r in rows]
    return out


def delete_account(db, user: User) -> dict:
    """Patients: delete everything. Carers: delete their data, anonymise the account."""
    if user.role == UserRole.provider:
        raise PermissionError("Doctor accounts are closed by your clinic, because your notes are part of patients' records.")
    found = owned_rows(db, user.id, _owner_cols(user))
    removed = 0
    for table in reversed(Base.metadata.sorted_tables):  # children before parents
        ids = found.get(table)
        if ids:
            pk = list(table.primary_key.columns)[0]
            removed += db.execute(delete(table).where(pk.in_(ids))).rowcount
    db.execute(delete(LoginThrottle).where(LoginThrottle.key == f"acct:{user.email}"))
    if user.role == UserRole.patient:
        db.execute(delete(User).where(User.id == user.id))
    else:
        from backend.models import CareInvite

        db.execute(update(CareInvite).where(CareInvite.used_by == user.id).values(used_by=None))
        db.execute(update(User).where(User.id == user.id).values(
            name="Former carer", email=f"deleted-{user.id}-{secrets.token_hex(4)}@deleted.invalid",
            hashed_password="!", conditions=None, accessibility_needs=None, date_of_birth=None))
    db.commit()
    return {"deleted_rows": removed, "account": "deleted" if user.role == UserRole.patient else "anonymised"}
