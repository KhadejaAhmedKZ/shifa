"""Signed-in sessions (security plan items 8-9).

* Access token: 15-minute JWT naming its session (sid). The browser keeps it in
  page memory only.
* Refresh token: random "<sid>.<secret>" in an HttpOnly, Secure, SameSite=Strict
  cookie. It rotates on every use. Presenting an old one again means it was
  copied: the whole session is revoked (theft detection). Two tabs refreshing
  at the same moment are allowed a short grace window.
* Sign out revokes the session; "sign out everywhere" revokes them all.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import HTTPException, Request, Response
from sqlalchemy import select, update

from backend.config import settings
from backend.models import User, UserSession
from backend.schemas import Token
from backend.utils.security import create_access_token, decode_token

REFRESH_COOKIE = "sanadi_refresh"
CSRF_HEADER = "x-sanadi-csrf"
GRACE = timedelta(seconds=30)


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _set_cookie(response: Response, value: str, max_age: int) -> None:
    response.set_cookie(REFRESH_COOKIE, value, max_age=max_age, httponly=True,
                        secure=settings.cookie_secure, samesite="strict", path="/")


def clear_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path="/", httponly=True,
                           secure=settings.cookie_secure, samesite="strict")


def _access(user: User, sid: str) -> Token:
    token = create_access_token(user.id, extra={"role": user.role.value}, sid=sid)
    return Token(access_token=token, user=user)


def start(db, user: User, request: Request | None, response: Response) -> Token:
    """New session after a full sign-in (password, plus code when needed)."""
    now = datetime.utcnow()
    sid, secret = secrets.token_hex(16), secrets.token_urlsafe(32)
    agent = (request.headers.get("user-agent", "") if request else "")[:120] or None
    db.add(UserSession(id=sid, user_id=user.id, refresh_hash=_hash(secret), created_at=now,
                       last_used_at=now, expires_at=now + timedelta(days=settings.refresh_days),
                       device=agent))
    db.commit()
    _set_cookie(response, f"{sid}.{secret}", settings.refresh_days * 86400)
    return _access(user, sid)


def revoke(db, sid: str, reason: str) -> None:
    db.execute(update(UserSession).where(UserSession.id == sid, UserSession.revoked_at.is_(None))
               .values(revoked_at=datetime.utcnow(), revoked_reason=reason))


def revoke_all(db, user_id: int, reason: str, keep: str | None = None) -> int:
    q = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if keep:
        q = q.where(UserSession.id != keep)
    return db.execute(q.values(revoked_at=datetime.utcnow(), revoked_reason=reason)).rowcount


def check_csrf(request: Request) -> None:
    """Cookie-authenticated calls need a custom header. Other sites cannot add one
    without passing our exact CORS allowlist, and SameSite=Strict keeps the cookie
    off cross-site requests anyway (two layers)."""
    if request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(403, "Missing security header. Please reload the page.")


def _active(row: UserSession | None, now: datetime) -> bool:
    return bool(row and not row.revoked_at and row.expires_at > now
                and now - row.last_used_at <= timedelta(hours=settings.refresh_idle_hours))


def refresh(db, raw: str | None, response: Response) -> Token:
    """Swap a refresh token for a new access token and a new refresh token."""
    sid, _, secret = (raw or "").partition(".")
    row = db.get(UserSession, sid) if sid and secret else None
    now = datetime.utcnow()
    if not _active(row, now):
        clear_cookie(response)
        raise HTTPException(401, "Please sign in again — your session has ended.")
    presented = _hash(secret)
    if hmac.compare_digest(presented, row.refresh_hash):
        new_secret = secrets.token_urlsafe(32)
        # Only one request can rotate a given token.
        won = db.execute(update(UserSession).where(
            UserSession.id == sid, UserSession.refresh_hash == presented
        ).values(prev_hash=presented, refresh_hash=_hash(new_secret), rotated_at=now, last_used_at=now)).rowcount
        db.commit()
        if won:
            _set_cookie(response, f"{sid}.{new_secret}", int((row.expires_at - now).total_seconds()))
        # If another tab rotated it a moment ago, the browser already holds the new cookie.
    elif row.prev_hash and hmac.compare_digest(presented, row.prev_hash) and row.rotated_at and now - row.rotated_at <= GRACE:
        pass  # two tabs refreshed together; the newest cookie is already set
    else:
        # An old refresh token came back after it was replaced: it was copied.
        revoke(db, sid, "refresh-reuse")
        db.commit()
        clear_cookie(response)
        raise HTTPException(401, "For your safety this session was signed out. Please sign in again.")
    user = db.get(User, row.user_id)
    return _access(user, sid)


def resolve_session(db, sid, user_id: int) -> User | None:
    """The user of an open session (not signed out, not past its limits)."""
    row = db.get(UserSession, sid) if sid else None
    if not row or row.revoked_at or row.user_id != user_id or row.expires_at <= datetime.utcnow():
        return None
    return db.get(User, row.user_id)


def resolve(db, token: str) -> tuple[User, dict] | None:
    """The user behind an access token, if its session is still open."""
    claims = decode_token(token)
    if not claims or "sid" not in claims:
        return None
    user = resolve_session(db, claims["sid"], int(claims["sub"]))
    return (user, claims) if user else None


def bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    return auth[7:] if auth.lower().startswith("bearer ") else ""


def list_for(db, user_id: int, current: str | None) -> list[dict]:
    now = datetime.utcnow()
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
                      .order_by(UserSession.last_used_at.desc())).all()
    return [{"id": r.id[:8], "this_device": r.id == current, "device": r.device or "Unknown device",
             "signed_in": r.created_at.isoformat() + "Z", "last_used": r.last_used_at.isoformat() + "Z"}
            for r in rows if _active(r, now)]
