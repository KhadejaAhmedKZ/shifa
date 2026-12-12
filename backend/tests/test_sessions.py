"""Security plan items 8-10: short tokens, rotating refresh, revocation, cookies, JWT checks."""
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

from fastapi.testclient import TestClient  # noqa: E402
import jwt  # noqa: E402

from backend.config import MissingSecretError, Settings, check_secrets, settings  # noqa: E402
from backend.database import SessionLocal, init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models import User, UserRole, UserSession  # noqa: E402
from backend.services import sessions  # noqa: E402
from backend.utils.security import create_access_token, create_step_token, decode_token, hash_password  # noqa: E402

init_db()
PW = "a long walk along the corniche"
CSRF = {"X-Sanadi-CSRF": "1"}
_n = 0


def browser():
    """A fresh 'browser' with its own cookie jar (https so Secure cookies are kept)."""
    return TestClient(app, base_url="https://testserver")


def make_user(role=UserRole.patient):
    global _n
    _n += 1
    db = SessionLocal()
    u = User(name=f"Session {_n}", email=f"session{_n}.{time.time_ns()}@example.com",
             hashed_password=hash_password(PW), role=role)
    db.add(u)
    db.commit()
    db.refresh(u)
    db.close()
    return u


def sign_in(b, user):
    r = b.post("/patients/login", json={"email": user.email, "password": PW})
    assert r.status_code == 200, r.text
    return r


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def ok(b, token):
    return b.get("/auth/sessions", headers=auth(token)).status_code == 200


class JWTChecks(unittest.TestCase):  # item 10
    def test_claims_and_lifetime(self):
        b, user = browser(), make_user()
        with mock.patch.object(settings, "jwt_expire_minutes", Settings.model_fields["jwt_expire_minutes"].default):
            claims = decode_token(sign_in(b, user).json()["access_token"])
        for key in ("sub", "iat", "exp", "jti", "sid"):
            self.assertIn(key, claims)
        self.assertEqual(claims["exp"] - claims["iat"], 15 * 60)

    def test_lifetime_is_capped_at_30_minutes(self):
        with mock.patch.object(settings, "jwt_expire_minutes", 1440):
            c = decode_token(create_access_token(1))
        self.assertEqual(c["exp"] - c["iat"], 30 * 60)

    def test_forged_and_incomplete_tokens_are_refused(self):
        now = int(time.time())
        good = {"sub": "1", "iat": now, "exp": now + 600, "jti": "x", "typ": "access", "sid": "s"}
        self.assertIsNotNone(decode_token(jwt.encode(good, settings.jwt_secret, algorithm="HS256")))
        # Another algorithm with the same secret, "none", and a wrong secret.
        self.assertIsNone(decode_token(jwt.encode(good, settings.jwt_secret, algorithm="HS512")))
        import base64
        import json as _json

        def b64(d):
            return base64.urlsafe_b64encode(_json.dumps(d).encode()).rstrip(b"=").decode()
        unsigned = b64({"alg": "none", "typ": "JWT"}) + "." + b64(good) + "."
        self.assertIsNone(decode_token(unsigned))
        self.assertIsNone(decode_token(jwt.encode(good, "another-secret-that-is-long-enough!!", algorithm="HS256")))
        for missing in ("iat", "exp", "sub", "jti"):
            bad = {k: v for k, v in good.items() if k != missing}
            self.assertIsNone(decode_token(jwt.encode(bad, settings.jwt_secret, algorithm="HS256")), missing)
        future = {**good, "iat": now + 3600}
        self.assertIsNone(decode_token(jwt.encode(future, settings.jwt_secret, algorithm="HS256")))
        expired = {**good, "iat": now - 1000, "exp": now - 10}
        self.assertIsNone(decode_token(jwt.encode(expired, settings.jwt_secret, algorithm="HS256")))

    def test_step_and_access_tokens_do_not_mix(self):
        self.assertIsNone(decode_token(create_step_token(1, "mfa")))
        self.assertIsNone(decode_token(create_access_token(1), purpose="mfa"))

    def test_token_without_open_session_is_refused(self):
        b = browser()
        self.assertEqual(b.get("/auth/sessions", headers=auth(create_access_token(make_user().id))).status_code, 401)

    def test_unsafe_algorithm_setting_stops_start_up(self):
        with self.assertRaises(MissingSecretError):
            check_secrets(Settings(_env_file=None, env="production", jwt_secret="x" * 40, anthropic_api_key="x" * 40,
                                   gemini_api_key="x" * 40, jwt_algorithm="none"))


class Cookies(unittest.TestCase):  # item 9
    def test_refresh_cookie_flags(self):
        r = sign_in(browser(), make_user())
        cookie = r.headers["set-cookie"]
        self.assertIn("sanadi_refresh=", cookie)
        for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
            self.assertIn(flag.lower(), cookie.lower())
        self.assertNotIn(r.cookies.get("sanadi_refresh") or "zz", r.text)  # never in the body

    def test_refresh_needs_csrf_header(self):
        b = browser()
        sign_in(b, make_user())
        self.assertEqual(b.post("/auth/refresh").status_code, 403)
        self.assertEqual(b.post("/auth/refresh", headers=CSRF).status_code, 200)

    def test_logout_needs_csrf_header(self):
        b = browser()
        sign_in(b, make_user())
        self.assertEqual(b.post("/auth/logout").status_code, 403)


class Rotation(unittest.TestCase):  # item 8
    def test_refresh_rotates_and_reuse_signs_the_session_out(self):
        b, user = browser(), make_user()
        token = sign_in(b, user).json()["access_token"]
        first = b.cookies.get("sanadi_refresh")
        r = b.post("/auth/refresh", headers=CSRF)
        self.assertEqual(r.status_code, 200)
        second = b.cookies.get("sanadi_refresh")
        self.assertNotEqual(first, second)
        self.assertEqual(first.split(".")[0], second.split(".")[0])  # same session, new secret
        new_token = r.json()["access_token"]
        self.assertTrue(ok(b, new_token))

        # A copied old refresh token, used after the grace window.
        db = SessionLocal()
        row = db.get(UserSession, first.split(".")[0])
        row.rotated_at = datetime.utcnow() - timedelta(minutes=5)
        db.commit()
        db.close()
        thief = browser()
        thief.cookies.set("sanadi_refresh", first, domain="testserver.local")
        r = thief.post("/auth/refresh", headers={**CSRF, "Cookie": f"sanadi_refresh={first}"})
        self.assertEqual(r.status_code, 401)
        # The whole session is gone, for the thief and the real user.
        self.assertFalse(ok(b, new_token))
        self.assertFalse(ok(b, token))
        self.assertEqual(b.post("/auth/refresh", headers=CSRF).status_code, 401)

    def test_two_tabs_refreshing_together_are_allowed(self):
        b = browser()
        sign_in(b, make_user())
        old = b.cookies.get("sanadi_refresh")
        self.assertEqual(b.post("/auth/refresh", headers=CSRF).status_code, 200)
        other_tab = b.post("/auth/refresh", headers={**CSRF, "Cookie": f"sanadi_refresh={old}"})
        self.assertEqual(other_tab.status_code, 200)

    def test_idle_and_absolute_limits(self):
        for field, delta in (("last_used_at", timedelta(hours=13)), ("expires_at", timedelta(days=-8))):
            b = browser()
            sign_in(b, make_user())
            sid = b.cookies.get("sanadi_refresh").split(".")[0]
            db = SessionLocal()
            row = db.get(UserSession, sid)
            setattr(row, field, (datetime.utcnow() - delta) if field == "last_used_at" else datetime.utcnow() + delta)
            db.commit()
            db.close()
            self.assertEqual(b.post("/auth/refresh", headers=CSRF).status_code, 401, field)


class Revocation(unittest.TestCase):  # item 8
    def test_logout_ends_this_device_at_once(self):
        b = browser()
        token = sign_in(b, make_user()).json()["access_token"]
        self.assertTrue(ok(b, token))
        self.assertEqual(b.post("/auth/logout", headers={**CSRF, **auth(token)}).status_code, 200)
        self.assertFalse(ok(b, token))  # still before its 15 minutes are up
        self.assertEqual(b.post("/auth/refresh", headers=CSRF).status_code, 401)

    def test_logout_everywhere(self):
        user = make_user()
        phone, laptop = browser(), browser()
        t_phone = sign_in(phone, user).json()["access_token"]
        t_laptop = sign_in(laptop, user).json()["access_token"]
        listed = laptop.get("/auth/sessions", headers=auth(t_laptop)).json()
        self.assertEqual(len(listed), 2)
        self.assertEqual(sum(s["this_device"] for s in listed), 1)
        r = laptop.post("/auth/logout-all", headers=auth(t_laptop))
        self.assertEqual(r.json()["signed_out_devices"], 2)
        self.assertFalse(ok(phone, t_phone))
        self.assertFalse(ok(laptop, t_laptop))
        self.assertEqual(phone.post("/auth/refresh", headers=CSRF).status_code, 401)

    def test_password_change_signs_out_other_devices_only(self):
        user = make_user()
        phone, laptop = browser(), browser()
        t_phone = sign_in(phone, user).json()["access_token"]
        t_laptop = sign_in(laptop, user).json()["access_token"]
        r = laptop.post("/auth/password/change", headers=auth(t_laptop),
                        json={"current_password": PW, "new_password": "sunrise over the gulf water"})
        self.assertEqual(r.json()["signed_out_devices"], 1)
        self.assertTrue(ok(laptop, t_laptop))
        self.assertFalse(ok(phone, t_phone))

    def test_password_reset_signs_out_everywhere(self):
        user = make_user()
        b = browser()
        token = sign_in(b, user).json()["access_token"]
        raw = b.post("/auth/password-reset/request", json={"email": user.email}).json()["dev_token"]
        b.post("/auth/password-reset/confirm", json={"token": raw, "new_password": "fresh start in the morning"})
        self.assertFalse(ok(b, token))

    def test_roles_and_records_still_guarded(self):
        b = browser()
        token = sign_in(b, make_user()).json()["access_token"]
        self.assertEqual(b.get("/providers/patients", headers=auth(token)).status_code, 403)


class Migration(unittest.TestCase):
    def test_sessions_table_reversible(self):
        from sqlalchemy import create_engine, inspect

        from backend import migrations
        eng = create_engine("sqlite://")
        from backend.database import Base
        Base.metadata.create_all(eng, tables=[Base.metadata.tables["users"]])
        migrations.upgrade("0003_sessions", bind=eng)
        self.assertIn("user_sessions", inspect(eng).get_table_names())
        migrations.downgrade("0003_sessions", bind=eng)
        self.assertEqual(inspect(eng).get_table_names(), ["users"])


if __name__ == "__main__":
    unittest.main()
