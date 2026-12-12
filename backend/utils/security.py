"""Password hashing and JWT helpers."""
from __future__ import annotations

import secrets
import time

import jwt  # PyJWT (replaced python-jose, whose ecdsa dependency has an unfixed advisory)
from passlib.context import CryptContext

from backend.config import settings

# bcrypt_sha256 = bcrypt (cost 12) over a SHA-256 pre-hash, so passwords past
# bcrypt's 72-byte limit are not silently cut. Plain bcrypt hashes from before
# still verify and are upgraded at the next successful sign-in.
BCRYPT_ROUNDS = 12
_pwd = CryptContext(
    schemes=["bcrypt_sha256", "bcrypt"],
    deprecated=["bcrypt"],
    bcrypt_sha256__rounds=BCRYPT_ROUNDS,
    bcrypt_sha256__min_rounds=BCRYPT_ROUNDS,
    bcrypt__min_rounds=BCRYPT_ROUNDS,
)


def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _pwd.verify(plain, hashed)
    except ValueError:  # unknown or disabled hash, e.g. "disabled"
        return False


def verify_and_upgrade(plain: str, hashed: str) -> tuple[bool, str | None]:
    """(matches, new hash to store or None). Re-hashes old or weaker hashes."""
    try:
        return _pwd.verify_and_update(plain, hashed)
    except ValueError:
        return False, None


ACCESS_MINUTES_MAX = 30
CLOCK_SKEW = 60  # seconds a token's "issued at" may be ahead of our clock


def access_minutes() -> int:
    return max(1, min(settings.jwt_expire_minutes, ACCESS_MINUTES_MAX))


def _now() -> int:
    return int(time.time())


def create_access_token(subject: str | int, extra: dict | None = None, sid: str | None = None) -> str:
    """Short-lived sign-in token. sid names the session (device) it belongs to."""
    now = _now()
    payload = {"sub": str(subject), "iat": now, "exp": now + access_minutes() * 60,
               "jti": secrets.token_urlsafe(12), "typ": "access"}
    if sid:
        payload["sid"] = sid
    if extra:
        payload.update({k: v for k, v in extra.items() if k not in payload})
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


_REQUIRED = {"require": ["exp", "iat", "sub", "jti"],
             "verify_exp": True, "verify_iat": True, "verify_signature": True}


def decode_token(token: str, purpose: str | None = None) -> dict | None:
    """Checks signature with the one pinned algorithm, and exp, iat, sub, jti.
    Sign-in tokens have typ "access"; step tokens (e.g. the multi-factor
    challenge) carry a purpose and are never accepted as sign-in."""
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != settings.jwt_algorithm:
            return None
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm], options=_REQUIRED)
    except jwt.PyJWTError:
        return None
    if not str(claims.get("sub", "")).isdigit() or claims["iat"] > _now() + CLOCK_SKEW:
        return None
    if purpose is None:
        return claims if claims.get("typ") == "access" and not claims.get("purpose") else None
    return claims if claims.get("purpose") == purpose and claims.get("typ") == "step" else None


def create_step_token(subject: str | int, purpose: str, minutes: int = 5, extra: dict | None = None) -> str:
    now = _now()
    payload = {**(extra or {}), "sub": str(subject), "iat": now, "exp": now + minutes * 60,
               "jti": secrets.token_urlsafe(12), "typ": "step", "purpose": purpose}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
