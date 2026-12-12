"""Rate limits on every route and a maximum request size (security plan item 26).

* Every route: ``rate_limit_per_minute`` (60) requests a minute per signed-in
  person, or per network address when not signed in.
* Stricter: sign-in and two-step codes 10/min, sign-up and password reset
  5/min, per network address (on top of the per-account lockout).
* The camera check-in proxy keeps its own 120/min limit (video frames).
* Request bodies: 1 MB, except photo uploads (8 MB) and camera check-ins (16 MB).

Counters live in this process's memory. With more than one server process,
each has its own counters (a shared store such as Redis would be needed).
"""
from __future__ import annotations

import time
from collections import defaultdict, deque

from starlette.responses import JSONResponse

from backend.config import settings

STRICT = {
    "/patients/login": ("signin", 10),
    "/auth/mfa/verify": ("signin", 10),
    "/patients/register": ("signup", 5),
    "/auth/password-reset/request": ("reset", 5),
    "/auth/password-reset/confirm": ("reset", 5),
}
OWN_LIMIT = ("/checkin/vitallens/",)
MB = 1024 * 1024
SIZE_LIMITS = {"/checkin/vitallens/": 16 * MB, "/chat/image": 8 * MB + 64 * 1024, "/meals/image": 8 * MB + 64 * 1024}
DEFAULT_MAX_BODY = 1 * MB

_hits: dict[str, deque] = defaultdict(deque)


def reset() -> None:
    _hits.clear()


def _strip_api(path: str) -> str:
    return path[4:] if path.startswith("/api/") else path


def max_body(path: str) -> int:
    path = _strip_api(path)
    for prefix, size in SIZE_LIMITS.items():
        if path.startswith(prefix):
            return size
    return DEFAULT_MAX_BODY


def _who(scope) -> str:
    from backend.services.auth_security import client_ip
    from backend.utils.security import decode_token
    from starlette.requests import Request

    request = Request(scope)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        claims = decode_token(auth[7:].strip())
        if claims and claims.get("sub"):
            return f"user:{claims['sub']}"
    return f"ip:{client_ip(request)}"


def _allow(key: str, limit: int, now: float) -> int:
    """0 if allowed, otherwise seconds to wait."""
    q = _hits[key]
    while q and now - q[0] >= 60:
        q.popleft()
    if len(q) >= limit:
        return int(60 - (now - q[0])) + 1
    q.append(now)
    return 0


def _too_many(wait: int):
    return JSONResponse({"detail": "Too many requests. Please wait a moment and try again."},
                        status_code=429, headers={"Retry-After": str(wait)})


def _too_big(limit: int):
    return JSONResponse({"detail": f"This request is too large (limit {limit // MB or 1} MB)."}, status_code=413)


class LimitsMiddleware:
    """Pure ASGI so it can count streamed bodies without reading them twice."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        path = _strip_api(scope["path"])

        if settings.rate_limits_enabled and not path.startswith(OWN_LIMIT):
            from backend.services.auth_security import client_ip
            from starlette.requests import Request

            now = time.monotonic()
            if path in STRICT:
                bucket, limit = STRICT[path]
                wait = _allow(f"{bucket}:{client_ip(Request(scope))}", limit, now)
            else:
                wait = _allow(_who(scope), settings.rate_limit_per_minute, now)
            if wait:
                return await _too_many(wait)(scope, receive, send)

        limit = max_body(scope["path"])
        length = dict(scope.get("headers") or []).get(b"content-length")
        if length is not None:
            try:
                if int(length) > limit:
                    return await _too_big(limit)(scope, receive, send)
            except ValueError:
                return await JSONResponse({"detail": "Bad Content-Length"}, status_code=400)(scope, receive, send)

        seen, too_big, replaced = 0, False, False

        async def counted():
            nonlocal seen, too_big
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    too_big = True
                    raise _BodyTooLarge()
            return message

        async def guarded_send(message):
            nonlocal replaced
            if too_big:  # whatever the route answered, the real answer is 413
                if not replaced:
                    replaced = True
                    await _too_big(limit)(scope, receive, send)
                return
            await send(message)

        try:
            return await self.app(scope, counted, guarded_send)
        except _BodyTooLarge:
            if not replaced:
                return await _too_big(limit)(scope, receive, send)


class _BodyTooLarge(Exception):
    pass
