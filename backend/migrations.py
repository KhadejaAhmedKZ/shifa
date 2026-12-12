"""Reversible schema changes. The app has no Alembic; each step lists exactly
the tables it adds, so downgrade removes only those and no existing data.

Data steps change values in place and can be undone:
"0005_field_encryption" encrypts the sensitive columns (item 18); its
downgrade decrypts them back to plain values. Nothing is deleted.

    python -m backend.migrations upgrade
    python -m backend.migrations downgrade 0002_signin_security
    python -m backend.migrations downgrade 0005_field_encryption
    python -m backend.migrations reencrypt     # after adding a new key to DATA_KEYS
"""
import re
import json
import sys

from sqlalchemy import text

from backend.database import Base, engine

STEPS = {
    # Items 5-7 of the security plan. Adds tables only; `users` is unchanged.
    "0002_signin_security": ["login_throttle", "password_resets", "user_mfa", "mfa_recovery_codes"],
    # Items 8-10: revocable sessions with rotating refresh tokens.
    "0003_sessions": ["user_sessions"],
    # Item 11: doctor-patient assignments and emergency (break-glass) access.
    "0004_care_access": ["care_assignments", "break_glass_access"],
    # Item 22: what each person agreed to at sign-up.
    "0006_consents": ["consents"],
    # Item 25: append-only security audit log.
    "0007_audit_log": ["audit_events"],
}


# ----------------------------------------------------------- data steps
_IDENT = re.compile(r"[a-z_][a-z0-9_]*")


def encrypted_columns():
    """Every (table, column, is_number) stored with field encryption."""
    from backend import models  # noqa: F401
    from backend.utils.crypto import EncryptedFloat, EncryptedText

    out = []
    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            if isinstance(col.type, (EncryptedText, EncryptedFloat)):
                out.append((table, col, isinstance(col.type, EncryptedFloat)))
    return out


def _rewrite(bind, change) -> int:
    """Apply change(raw, context, is_number) → new raw (or None to keep) to
    every encrypted column, reading and writing the stored values directly."""
    from sqlalchemy import inspect

    existing = set(inspect(bind).get_table_names())
    changed = 0
    with bind.begin() as conn:
        for table, col, is_number in encrypted_columns():
            if table.name not in existing:
                continue
            pk = [c.name for c in table.primary_key.columns]
            # Item 28: names come from our own models, never from users; values
            # are always bound parameters. Refuse anything that is not a plain name.
            for ident in (table.name, col.name, *pk):
                if not _IDENT.fullmatch(ident):
                    raise ValueError(f"unsafe identifier {ident!r}")
            rows = conn.execute(text(f'SELECT {", ".join(pk)}, "{col.name}" FROM "{table.name}" '
                                     f'WHERE "{col.name}" IS NOT NULL')).all()
            where = " AND ".join(f'"{k}" = :pk{i}' for i, k in enumerate(pk))
            for row in rows:
                new = change(row[-1], f"{table.name}.{col.name}", is_number)
                if new is not None and new != row[-1]:
                    conn.execute(text(f'UPDATE "{table.name}" SET "{col.name}" = :v WHERE {where}'),
                                 {"v": new, **{f"pk{i}": row[i] for i in range(len(pk))}})
                    changed += 1
    return changed


def encrypt_all(bind=None) -> int:
    """Encrypt values still stored in plain form."""
    from backend.utils import crypto

    def change(raw, ctx, is_number):
        if crypto.is_encrypted(raw):
            return None
        return crypto.encrypt(json.dumps(float(raw)) if is_number else str(raw), ctx)
    return _rewrite(bind or engine, change)


def decrypt_all(bind=None) -> int:
    """Undo encrypt_all: store plain values again (numbers as numbers)."""
    from backend.utils import crypto

    def change(raw, ctx, is_number):
        if not crypto.is_encrypted(raw):
            return None
        plain = crypto.decrypt(raw, ctx)
        return float(json.loads(plain)) if is_number else plain
    return _rewrite(bind or engine, change)


def reencrypt(bind=None) -> int:
    """Key rotation: re-encrypt every value not yet under the active key."""
    from backend.utils import crypto

    active = crypto.active_key_id()

    def change(raw, ctx, is_number):
        if crypto.is_encrypted(raw) and crypto.key_id_of(raw) == active:
            return None
        plain = crypto.decrypt(raw, ctx) if crypto.is_encrypted(raw) else (
            json.dumps(float(raw)) if is_number else str(raw))
        return crypto.encrypt(plain, ctx)
    return _rewrite(bind or engine, change)


DATA_STEPS = {"0005_field_encryption": (encrypt_all, decrypt_all)}


def _tables(step):
    from backend import models  # noqa: F401  (registers the tables)
    return [Base.metadata.tables[name] for name in STEPS[step]]


def upgrade(step=None, bind=engine):
    for name in ([step] if step else [*STEPS, *DATA_STEPS]):
        if name in DATA_STEPS:
            DATA_STEPS[name][0](bind)
        else:
            Base.metadata.create_all(bind=bind, tables=_tables(name))


def downgrade(step, bind=engine):
    if step in DATA_STEPS:
        DATA_STEPS[step][1](bind)
        return
    Base.metadata.drop_all(bind=bind, tables=list(reversed(_tables(step))))


if __name__ == "__main__":
    action, *rest = sys.argv[1:] or ["upgrade"]
    if action == "reencrypt":
        print("reencrypt done:", reencrypt(), "values")
    else:
        {"upgrade": lambda: upgrade(*rest), "downgrade": lambda: downgrade(*rest)}[action]()
        print(action, "done:", rest or [*STEPS, *DATA_STEPS])
