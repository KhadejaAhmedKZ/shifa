"""Sign-in security: password rules, breach check, lockout, reset tokens, TOTP.

Nothing here logs or returns a password, token or code.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import struct
import time
from datetime import datetime, timedelta
from urllib.parse import quote

import httpx
from sqlalchemy import select, update

from backend.config import settings
from backend.models import LoginThrottle, MFARecoveryCode, Notification, PasswordReset, UserMFA

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- passwords
# A small offline list, checked even when the breach service is unreachable.
_COMMON = {
    "password", "password1", "password123", "passw0rd", "qwerty", "qwerty123", "123456789",
    "12345678", "1234567890", "111111111", "iloveyou", "letmein", "welcome", "admin",
    "abc12345", "12345678a", "sanadi", "sanadiai", "shifa", "demo1234",
}
HIBP_URL = "https://api.pwnedpasswords.com/range/"


def is_breached(password: str) -> bool | None:
    """True/False from Have I Been Pwned, or None if it could not be reached.

    k-anonymity: only the first 5 hex characters of the SHA-1 hash are sent;
    the match happens here. Padding hides the real size of the answer."""
    digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    try:
        r = httpx.get(HIBP_URL + prefix, timeout=3.0,
                      headers={"Add-Padding": "true", "User-Agent": "sanadi-password-check"})
        r.raise_for_status()
    except httpx.HTTPError:
        log.warning("Breached-password service unreachable; using the offline list only.")
        return None
    for line in r.text.splitlines():
        tail, _, count = line.partition(":")
        if tail.strip() == suffix and count.strip() not in ("", "0"):
            return True
    return False


def password_problems(password: str, email: str = "", name: str = "") -> list[str]:
    """Plain-language reasons a new password is refused (empty = accepted)."""
    lo, hi = settings.password_min_length, settings.password_max_length
    if len(password) < lo:
        return [f"Use at least {lo} characters. A short sentence you will remember works well."]
    if len(password) > hi:
        return [f"Use at most {hi} characters."]
    simple = "".join(password.lower().split())
    personal = {email.lower(), email.lower().split("@")[0], "".join(name.lower().split())} - {""}
    if simple in _COMMON or simple in personal or len(set(password)) <= 2:
        return ["That password is too easy to guess. Please choose another."]
    if settings.breach_check and is_breached(password):
        return ["That password has appeared in a data breach elsewhere. Please choose another."]
    return []


# ---------------------------------------------------------------- lockout
def _steps() -> list[int]:
    return [int(x) for x in settings.login_lock_steps.split(",") if x.strip()] or [1]


def client_ip(request) -> str:
    hops = settings.trusted_proxy_hops
    forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if hops > 0 and len(forwarded) >= hops:
        return forwarded[-hops]
    return request.client.host if request.client else "unknown"


def throttle_keys(email: str, ip: str) -> list[tuple[str, int]]:
    return [(f"acct:{email.lower()}", settings.login_max_failures),
            (f"ip:{ip}", settings.login_ip_max_failures)]


def locked_minutes(db, keys) -> int:
    """Minutes left on the longest active pause, or 0."""
    now = datetime.utcnow()
    left = 0
    for key, _ in keys:
        row = db.get(LoginThrottle, key)
        if row and row.locked_until and row.locked_until > now:
            left = max(left, int((row.locked_until - now).total_seconds() // 60) + 1)
    return left


def record_failure(db, keys) -> None:
    now = datetime.utcnow()
    steps = _steps()
    for key, limit in keys:
        row = db.get(LoginThrottle, key)
        if row is None:
            row = LoginThrottle(key=key, failures=0)
            db.add(row)
        # A quiet day forgives old mistakes.
        if row.last_failure and now - row.last_failure > timedelta(hours=24):
            row.failures = 0
        row.failures = (row.failures or 0) + 1
        row.last_failure = now
        if row.failures >= limit:
            minutes = steps[min(row.failures - limit, len(steps) - 1)]
            row.locked_until = now + timedelta(minutes=minutes)
    db.commit()


def clear_failures(db, keys) -> None:
    for key, _ in keys:
        row = db.get(LoginThrottle, key)
        if row:
            db.delete(row)
    db.commit()


# ---------------------------------------------------------------- notifications
def notify(db, user_id: int, title: str, body: str) -> None:
    db.add(Notification(recipient_id=user_id, title=title, body=body, urgent=True))


def security_notice(db, user_id: int, what: str) -> None:
    notify(db, user_id, f"Security: {what}",
           f"{what} on {datetime.utcnow():%d %b %Y, %H:%M} UTC. If this was not you, "
           "reset your password now and tell your carer or clinic.")


# ---------------------------------------------------------------- password reset
def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def issue_reset_token(db, user_id: int) -> str:
    """Returns the raw token once; only its hash is stored. Older links stop working."""
    now = datetime.utcnow()
    db.execute(update(PasswordReset).where(PasswordReset.user_id == user_id,
                                           PasswordReset.used_at.is_(None)).values(used_at=now))
    raw = secrets.token_urlsafe(32)
    db.add(PasswordReset(user_id=user_id, token_hash=_sha256(raw),
                         expires_at=now + timedelta(minutes=settings.reset_token_minutes)))
    db.commit()
    return raw


def use_reset_token(db, raw: str) -> int | None:
    """Claims the token atomically. Returns the user id, or None if invalid, used or expired."""
    now = datetime.utcnow()
    row = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == _sha256(raw)))
    if not row or row.used_at or row.expires_at < now:
        return None
    claimed = db.execute(update(PasswordReset).where(
        PasswordReset.id == row.id, PasswordReset.used_at.is_(None)).values(used_at=now))
    return row.user_id if claimed.rowcount == 1 else None


# ---------------------------------------------------------------- TOTP (RFC 6238)
STEP_SECONDS = 30


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def totp_code(secret: str, step: int) -> str:
    key = base64.b32decode(secret, casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def otpauth_uri(secret: str, email: str) -> str:
    label = quote(f"Sanadi AI:{email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer=Sanadi%20AI&digits=6&period=30"


def verify_totp(mfa: UserMFA, code: str, now: float | None = None) -> bool:
    """Accepts the current code or one step either side; each code works once."""
    code = "".join(code.split())
    if len(code) != 6 or not code.isdigit():
        return False
    current = int((now if now is not None else time.time()) // STEP_SECONDS)
    for step in (current - 1, current, current + 1):
        if step > (mfa.last_step or 0) and hmac.compare_digest(totp_code(mfa.secret, step), code):
            mfa.last_step = step
            return True
    return False


# ---------------------------------------------------------------- recovery codes
def _code_hash(user_id: int, code: str) -> str:
    return _sha256(f"{user_id}:{''.join(code.lower().split()).replace('-', '')}")


def new_recovery_codes(db, user_id: int, count: int = 10) -> list[str]:
    """Replaces any old codes. The plain codes are returned once and never stored."""
    db.query(MFARecoveryCode).filter(MFARecoveryCode.user_id == user_id).delete()
    codes = []
    for _ in range(count):
        raw = base64.b32encode(secrets.token_bytes(8)).decode("ascii").lower().rstrip("=")[:12]
        code = f"{raw[:4]}-{raw[4:8]}-{raw[8:12]}"
        codes.append(code)
        db.add(MFARecoveryCode(user_id=user_id, code_hash=_code_hash(user_id, code)))
    return codes


def use_recovery_code(db, user_id: int, code: str) -> bool:
    row = db.scalar(select(MFARecoveryCode).where(
        MFARecoveryCode.user_id == user_id, MFARecoveryCode.used_at.is_(None),
        MFARecoveryCode.code_hash == _code_hash(user_id, code)))
    if not row:
        return False
    row.used_at = datetime.utcnow()
    return True


def mfa_required_for(role_value: str) -> bool:
    return role_value in {r.strip() for r in settings.mfa_required_roles.split(",") if r.strip()}
