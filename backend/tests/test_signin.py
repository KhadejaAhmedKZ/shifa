"""Security plan items 3-7: password rules, hashing, lockout, reset, MFA."""
import hashlib
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from passlib.hash import bcrypt  # noqa: E402

from backend.config import settings  # noqa: E402
from backend.database import SessionLocal, init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models import (  # noqa: E402
    LoginThrottle, MFARecoveryCode, Notification, PasswordReset, User, UserMFA, UserRole,
)
from backend.services import auth_security as sec  # noqa: E402
from backend.utils.security import hash_password  # noqa: E402

init_db()
client = TestClient(app)
GOOD = "lemon tree by the quiet sea"
_n = 0


def make_user(password=GOOD, role=UserRole.patient, hashed=None):
    global _n
    _n += 1
    db = SessionLocal()
    u = User(name=f"Test {_n}", email=f"signin{_n}.{int(time.time()*1000)}@example.com",
             hashed_password=hashed or hash_password(password), role=role)
    db.add(u)
    db.commit()
    db.refresh(u)
    db.close()
    return u


def login(email, password=GOOD):
    return client.post("/patients/login", json={"email": email, "password": password})


def notices(user_id):
    db = SessionLocal()
    try:
        return [n.title for n in db.query(Notification).filter_by(recipient_id=user_id)]
    finally:
        db.close()


class PasswordRules(unittest.TestCase):  # item 3
    def test_length_not_composition(self):
        self.assertTrue(sec.password_problems("x1!" * 4))  # 12 chars, too short
        self.assertEqual(sec.password_problems("long words only here"), [])  # no digits needed
        self.assertTrue(sec.password_problems("a" * 129 + "bcd"))
        self.assertEqual(sec.password_problems("b" * 60 + "cdef"), [])  # up to 128 is fine

    def test_guessable_and_personal_rejected(self):
        self.assertTrue(sec.password_problems("aaaaaaaaaaaaaaaaaa"))
        self.assertTrue(sec.password_problems("mona.ahmed.longname@example.com", email="mona.ahmed.longname@example.com"))

    def test_register_uses_the_rule(self):
        r = client.post("/patients/register", json={"consent": True, "name": "Short Pw", "email": "shortpw@example.com",
                                                    "password": "abc12345678"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("15", r.text)
        ok = client.post("/patients/register", json={"consent": True, "name": "Long Pw", "email": "longpw@example.com",
                                                     "password": "my blue kettle sings"})
        self.assertEqual(ok.status_code, 201, ok.text)

    def test_breach_check_sends_only_five_hash_characters(self):
        pw = "correct horse battery staple"
        digest = hashlib.sha1(pw.encode()).hexdigest().upper()
        sent = {}

        def fake_get(url, **kw):
            sent["url"], sent["headers"] = url, kw.get("headers", {})
            return httpx.Response(200, text=f"0000000000000000000000000000000000A:0\n{digest[5:]}:3861493\n",
                                  request=httpx.Request("GET", url))

        with mock.patch.object(settings, "breach_check", True), mock.patch("httpx.get", fake_get):
            self.assertIn("breach", sec.password_problems(pw)[0])
        self.assertTrue(sent["url"].endswith("/range/" + digest[:5]))
        self.assertNotIn(digest[5:], sent["url"])
        self.assertNotIn(pw, sent["url"])
        self.assertEqual(sent["headers"].get("Add-Padding"), "true")

    def test_padding_rows_and_outage_do_not_block(self):
        pw = "a fresh phrase nobody used"
        digest = hashlib.sha1(pw.encode()).hexdigest().upper()
        pad = httpx.Response(200, text=f"{digest[5:]}:0\n", request=httpx.Request("GET", "x"))
        with mock.patch.object(settings, "breach_check", True):
            with mock.patch("httpx.get", return_value=pad):
                self.assertEqual(sec.password_problems(pw), [])
            with mock.patch("httpx.get", side_effect=httpx.ConnectError("down")):
                self.assertEqual(sec.password_problems(pw), [])  # offline list still applies


class Hashing(unittest.TestCase):  # item 4
    def test_new_hashes_are_bcrypt_sha256_cost_12(self):
        h = hash_password(GOOD)
        self.assertTrue(h.startswith("$bcrypt-sha256$"))
        self.assertIn("12$", h)

    def test_old_hash_is_upgraded_at_sign_in(self):
        user = make_user(hashed=bcrypt.using(rounds=10).hash(GOOD))
        self.assertEqual(login(user.email).status_code, 200)
        db = SessionLocal()
        self.assertTrue(db.get(User, user.id).hashed_password.startswith("$bcrypt-sha256$"))
        db.close()
        self.assertEqual(login(user.email).status_code, 200)


class Lockout(unittest.TestCase):  # item 6
    def test_stored_in_database_with_growing_pauses(self):
        user = make_user()
        for _ in range(5):
            self.assertEqual(login(user.email, "wrong but long enough").status_code, 401)
        self.assertEqual(login(user.email).status_code, 429)  # even the right password waits
        db = SessionLocal()
        row = db.get(LoginThrottle, f"acct:{user.email}")
        first = row.locked_until - row.last_failure
        self.assertAlmostEqual(first.total_seconds(), 60, delta=2)
        row.locked_until = datetime.utcnow() - timedelta(seconds=1)  # pause over
        db.commit()
        db.close()
        self.assertEqual(login(user.email, "wrong again and again").status_code, 401)
        db = SessionLocal()
        row = db.get(LoginThrottle, f"acct:{user.email}")
        self.assertAlmostEqual((row.locked_until - row.last_failure).total_seconds(), 120, delta=2)
        db.close()

    def test_pause_schedule_caps_at_30_minutes(self):
        keys = [("acct:schedule@example.com", 5)]
        db = SessionLocal()
        seen = []
        for _ in range(12):
            sec.record_failure(db, keys)
            row = db.get(LoginThrottle, keys[0][0])
            if row.locked_until:
                seen.append(round((row.locked_until - row.last_failure).total_seconds() / 60))
        self.assertEqual(seen, [1, 2, 5, 10, 30, 30, 30, 30])
        sec.clear_failures(db, keys)
        db.close()

    def test_per_network_limit(self):
        keys = sec.throttle_keys("anyone@example.com", "203.0.113.9")
        db = SessionLocal()
        for i in range(settings.login_ip_max_failures):
            sec.record_failure(db, [keys[1]])
        self.assertGreater(sec.locked_minutes(db, keys), 0)
        self.assertEqual(sec.locked_minutes(db, sec.throttle_keys("anyone@example.com", "198.51.100.1")), 0)
        sec.clear_failures(db, keys)
        db.close()

    def test_unknown_account_gets_the_same_answer(self):
        user = make_user()
        wrong = login(user.email, "not the right password")
        missing = login("nobody.at.all@example.com", "not the right password")
        self.assertEqual((wrong.status_code, wrong.json()), (missing.status_code, missing.json()))

    def test_forwarded_address_only_trusted_with_proxy_hops(self):
        req = mock.Mock(headers={"x-forwarded-for": "1.1.1.1, 10.0.0.2"}, client=mock.Mock(host="10.0.0.9"))
        self.assertEqual(sec.client_ip(req), "10.0.0.9")
        with mock.patch.object(settings, "trusted_proxy_hops", 1):
            self.assertEqual(sec.client_ip(req), "10.0.0.2")


class PasswordReset_(unittest.TestCase):  # item 7
    def request(self, email):
        return client.post("/auth/password-reset/request", json={"email": email})

    def test_same_reply_for_unknown_email(self):
        a = self.request(make_user().email).json()
        b = self.request("ghost.person@example.com").json()
        self.assertEqual(a["message"], b["message"])
        self.assertNotIn("dev_token", b)

    def test_single_use_and_notifies(self):
        user = make_user()
        token = self.request(user.email).json()["dev_token"]
        db = SessionLocal()
        stored = db.query(PasswordReset).filter_by(user_id=user.id).one()
        self.assertNotEqual(stored.token_hash, token)  # only the hash is kept
        self.assertAlmostEqual((stored.expires_at - stored.created_at).total_seconds(), 900, delta=5)
        db.close()
        new = "a brand new walking route"
        weak = client.post("/auth/password-reset/confirm", json={"token": token, "new_password": "tooshort"})
        self.assertEqual(weak.status_code, 422)  # link still works after a refused password
        ok = client.post("/auth/password-reset/confirm", json={"token": token, "new_password": new})
        self.assertEqual(ok.status_code, 200, ok.text)
        again = client.post("/auth/password-reset/confirm", json={"token": token, "new_password": new + " x"})
        self.assertEqual(again.status_code, 400)
        self.assertEqual(login(user.email, new).status_code, 200)
        self.assertEqual(login(user.email).status_code, 401)
        self.assertIn("Security: Your password was reset", notices(user.id))

    def test_expired_and_replaced_links_fail(self):
        user = make_user()
        first = self.request(user.email).json()["dev_token"]
        second = self.request(user.email).json()["dev_token"]
        r = client.post("/auth/password-reset/confirm", json={"token": first, "new_password": "older link attempt now"})
        self.assertEqual(r.status_code, 400)
        db = SessionLocal()
        for row in db.query(PasswordReset).filter_by(user_id=user.id):
            row.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()
        db.close()
        r = client.post("/auth/password-reset/confirm", json={"token": second, "new_password": "expired link attempt now"})
        self.assertEqual(r.status_code, 400)

    def test_token_never_returned_in_production(self):
        with mock.patch.object(settings, "env", "production"):
            self.assertNotIn("dev_token", self.request(make_user().email).json())

    def test_change_password_needs_current_and_notifies(self):
        user = make_user()
        h = {"Authorization": f"Bearer {login(user.email).json()['access_token']}"}
        bad = client.post("/auth/password/change", json={"current_password": "wrong", "new_password": "x" * 20}, headers=h)
        self.assertEqual(bad.status_code, 403)
        ok = client.post("/auth/password/change", json={"current_password": GOOD,
                                                         "new_password": "evening tea with friends"}, headers=h)
        self.assertEqual(ok.status_code, 200)
        self.assertIn("Security: Your password was changed", notices(user.id))


class MultiFactor(unittest.TestCase):  # item 5
    def test_rfc6238_vector(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
        self.assertEqual(sec.totp_code(secret, 59 // 30), "287082")
        self.assertEqual(sec.totp_code(secret, 1111111109 // 30), "081804")

    def enroll(self, user):
        h = {"Authorization": f"Bearer {login(user.email).json()['access_token']}"}
        setup = client.post("/auth/mfa/setup", json={}, headers=h).json()
        self.assertTrue(setup["otpauth_uri"].startswith("otpauth://totp/"))
        step = int(time.time() // 30)
        r = client.post("/auth/mfa/enable", json={"code": sec.totp_code(setup["secret"], step)}, headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        return setup["secret"], step, r.json()["recovery_codes"], h

    def test_enrol_then_sign_in_needs_code(self):
        user = make_user()
        secret, step, codes, h = self.enroll(user)
        self.assertEqual(len(codes), 10)
        db = SessionLocal()
        stored = [r.code_hash for r in db.query(MFARecoveryCode).filter_by(user_id=user.id)]
        db.close()
        self.assertEqual(len(stored), 10)
        self.assertFalse(set(codes) & set(stored))  # hashed, not plain
        self.assertIn("Security: Two-step sign-in was turned on", notices(user.id))

        first = login(user.email).json()
        self.assertTrue(first["mfa_required"])
        self.assertIsNone(first["access_token"])
        # The challenge token is not a sign-in token.
        self.assertEqual(client.get("/auth/mfa/status", headers={"Authorization": f"Bearer {first['mfa_token']}"}).status_code, 401)

        same = sec.totp_code(secret, step)  # already used to enable: replay refused
        self.assertEqual(client.post("/auth/mfa/verify", json={"mfa_token": first["mfa_token"], "code": same}).status_code, 401)
        nxt = sec.totp_code(secret, step + 1)
        ok = client.post("/auth/mfa/verify", json={"mfa_token": first["mfa_token"], "code": nxt})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertTrue(ok.json()["access_token"])

    def test_recovery_code_works_once(self):
        user = make_user()
        _, _, codes, _ = self.enroll(user)
        for expected in (200, 401):
            t = login(user.email).json()["mfa_token"]
            r = client.post("/auth/mfa/verify", json={"mfa_token": t, "recovery_code": codes[0].upper()})
            self.assertEqual(r.status_code, expected)
        self.assertIn("Security: A recovery code was used to sign in", notices(user.id))

    def test_wrong_codes_count_towards_lockout(self):
        user = make_user()
        self.enroll(user)
        t = login(user.email).json()["mfa_token"]
        for _ in range(5):
            client.post("/auth/mfa/verify", json={"mfa_token": t, "code": "000000"})
        self.assertEqual(client.post("/auth/mfa/verify", json={"mfa_token": t, "code": "123456"}).status_code, 429)

    def test_disable_needs_password_and_code(self):
        user = make_user()
        secret, step, _, h = self.enroll(user)
        later = (step + 1) * 30 + 1
        with mock.patch("backend.services.auth_security.time.time", return_value=later):
            bad = client.post("/auth/mfa/disable", json={"password": "wrong", "code": sec.totp_code(secret, step + 1)}, headers=h)
            self.assertEqual(bad.status_code, 403)
        with mock.patch("backend.services.auth_security.time.time", return_value=later + 30):
            ok = client.post("/auth/mfa/disable", json={"password": GOOD, "code": sec.totp_code(secret, step + 2)}, headers=h)
            self.assertEqual(ok.status_code, 200, ok.text)
        self.assertTrue(login(user.email).json()["access_token"])
        self.assertIn("Security: Two-step sign-in was turned off", notices(user.id))

    def test_required_role_must_enrol_before_signing_in(self):
        carer = make_user(role=UserRole.caregiver)
        with mock.patch.object(settings, "mfa_required_roles", "provider,caregiver"):
            first = login(carer.email).json()
            self.assertTrue(first["mfa_setup_required"])
            self.assertIsNone(first["access_token"])
            setup = client.post("/auth/mfa/setup", json={"mfa_token": first["mfa_token"]}).json()
            code = sec.totp_code(setup["secret"], int(time.time() // 30))
            done = client.post("/auth/mfa/enable", json={"code": code, "mfa_token": first["mfa_token"]}).json()
            self.assertTrue(done["session"]["access_token"])
            h = {"Authorization": f"Bearer {done['session']['access_token']}"}
            self.assertTrue(client.get("/auth/mfa/status", headers=h).json()["required"])
            self.assertEqual(client.post("/auth/mfa/disable", json={"password": GOOD, "code": "000000"}, headers=h).status_code, 403)
        patient = make_user()
        with mock.patch.object(settings, "mfa_required_roles", "provider,caregiver"):
            self.assertTrue(login(patient.email).json()["access_token"])  # optional for older adults


class NoSecretsInErrors(unittest.TestCase):  # found while testing in the browser
    def test_database_errors_hide_values(self):
        from sqlalchemy.exc import IntegrityError
        user = make_user()
        db = SessionLocal()
        db.add(UserMFA(user_id=user.id, secret="SECRETVALUEAAAAAAAAAAAAAAAAAAAAA"))
        db.commit()
        db.add(UserMFA(user_id=user.id, secret="SECRETVALUEBBBBBBBBBBBBBBBBBBBBB"))
        with self.assertRaises(IntegrityError) as ctx:
            db.commit()
        db.rollback()
        db.close()
        self.assertNotIn("SECRETVALUE", str(ctx.exception))

    def test_repeated_setup_keeps_one_row(self):
        user = make_user()
        h = {"Authorization": f"Bearer {login(user.email).json()['access_token']}"}
        a = client.post("/auth/mfa/setup", json={}, headers=h)
        b = client.post("/auth/mfa/setup", json={}, headers=h)
        self.assertEqual((a.status_code, b.status_code), (200, 200))
        db = SessionLocal()
        row = db.get(UserMFA, user.id)
        # Same pending key every time, so the screen always matches what is stored.
        self.assertEqual(a.json()["secret"], b.json()["secret"])
        self.assertEqual(row.secret, b.json()["secret"])
        db.close()


class Migration(unittest.TestCase):
    def test_upgrade_and_downgrade_touch_only_new_tables(self):
        from sqlalchemy import create_engine, inspect

        from backend import migrations
        from backend.database import Base
        eng = create_engine("sqlite://")
        Base.metadata.create_all(eng, tables=[Base.metadata.tables["users"]])
        migrations.upgrade(bind=eng)
        names = set(inspect(eng).get_table_names())
        self.assertTrue({"login_throttle", "password_resets", "user_mfa", "mfa_recovery_codes",
                         "user_sessions"} <= names)
        self.assertTrue({"care_assignments", "break_glass_access", "consents"} <= names)
        migrations.downgrade("0007_audit_log", bind=eng)
        migrations.downgrade("0006_consents", bind=eng)
        self.assertNotIn("consents", inspect(eng).get_table_names())
        migrations.downgrade("0004_care_access", bind=eng)
        self.assertFalse({"care_assignments", "break_glass_access"} & set(inspect(eng).get_table_names()))
        migrations.downgrade("0003_sessions", bind=eng)
        self.assertNotIn("user_sessions", inspect(eng).get_table_names())
        migrations.downgrade("0002_signin_security", bind=eng)
        self.assertEqual(set(inspect(eng).get_table_names()), {"users"})


if __name__ == "__main__":
    unittest.main()
