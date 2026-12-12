"""Security plan items 16, 18, 19: HTTPS only, field-level encryption, no secrets in logs."""
import io
import logging
import os
import tempfile
import time
import unittest
from unittest import mock

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

from backend import migrations  # noqa: E402
from backend import models as m  # noqa: E402
from backend.config import (MissingSecretError, Settings, check_secrets,  # noqa: E402
                            database_tls_problems, secure_database_url, settings)
from backend.database import Base, SessionLocal, engine, init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.utils import crypto  # noqa: E402
from backend.utils.logger import RedactingFormatter, redact  # noqa: E402
from backend.utils.security import hash_password  # noqa: E402

init_db()
K1 = "k1:" + "a" * 20 + "first-test-key-0001"
K2 = "k2:" + "b" * 20 + "second-test-key-002"


def keys(raw):
    return mock.patch.object(settings, "data_keys", raw)


def raw_value(table, column, row_id, bind=engine):
    with bind.connect() as c:
        return c.execute(text(f'SELECT "{column}" FROM "{table}" WHERE id = :i'), {"i": row_id}).scalar()


def make_patient():
    db = SessionLocal()
    u = m.User(name="Enc patient", email=f"enc.{time.time_ns()}@example.com",
               hashed_password=hash_password("a calm evening walk"), role=m.UserRole.patient,
               conditions="Type 2 diabetes")
    db.add(u)
    db.commit()
    db.refresh(u)
    db.close()
    return u


# ---------------------------------------------------------------- item 18
class FieldEncryption(unittest.TestCase):
    def test_round_trip_and_fresh_nonce(self):
        with keys(K1):
            a = crypto.encrypt("knee pain at night", "symptom_logs.description")
            b = crypto.encrypt("knee pain at night", "symptom_logs.description")
            self.assertNotEqual(a, b)  # random nonce per value
            self.assertTrue(a.startswith("enc:k1:"))
            self.assertNotIn("knee", a)
            self.assertEqual(crypto.decrypt(a, "symptom_logs.description"), "knee pain at night")

    def test_stored_values_are_ciphertext(self):
        p = make_patient()
        db = SessionLocal()
        s = m.SymptomLog(patient_id=p.id, description="dizzy after new tablets", pain_level=3)
        med = m.Medication(patient_id=p.id, name="Metformin", dosage="500 mg")
        c = m.CheckIn(patient_id=p.id, heart_rate=72.5, respiratory_rate=14.0)
        db.add_all([s, med, c])
        db.commit()
        ids = (s.id, med.id, c.id)
        db.close()

        for table, col, rid, plain in (("symptom_logs", "description", ids[0], "dizzy"),
                                       ("medications", "name", ids[1], "Metformin"),
                                       ("checkins", "heart_rate", ids[2], "72.5"),
                                       ("users", "conditions", p.id, "diabetes")):
            stored = raw_value(table, col, rid)
            self.assertTrue(crypto.is_encrypted(stored), f"{table}.{col}")
            self.assertNotIn(plain, stored)

        db = SessionLocal()  # the app still reads plain values
        self.assertEqual(db.get(m.SymptomLog, ids[0]).description, "dizzy after new tablets")
        self.assertEqual(db.get(m.Medication, ids[1]).dosage, "500 mg")
        self.assertEqual(db.get(m.CheckIn, ids[2]).heart_rate, 72.5)
        self.assertIsNone(db.get(m.CheckIn, ids[2]).hrv_sdnn)
        db.close()

    def test_tampering_and_column_swap_fail(self):
        with keys(K1):
            v = crypto.encrypt("Metformin", "medications.name")
            with self.assertRaises(crypto.DecryptionError):
                crypto.decrypt(v, "symptom_logs.description")  # moved to another column
            broken = v[:-4] + ("AAAA" if not v.endswith("AAAA") else "BBBB")
            with self.assertRaises(crypto.DecryptionError) as err:
                crypto.decrypt(broken, "medications.name")
            self.assertNotIn("Metformin", str(err.exception))

    def test_missing_key_is_an_error_not_garbage(self):
        with keys(K1):
            v = crypto.encrypt("x", "t.c")
        with keys(K2), self.assertRaises(crypto.DecryptionError):
            crypto.decrypt(v, "t.c")

    def test_key_rotation(self):
        eng = create_engine("sqlite://")
        Base.metadata.create_all(eng, tables=[Base.metadata.tables["users"], Base.metadata.tables["symptom_logs"]])
        with keys(K1), eng.begin() as c:
            c.execute(text("INSERT INTO users (id, name, email, hashed_password, role, conditions, created_at) "
                           "VALUES (1, 'R', 'r@x', 'h', 'patient', :c, CURRENT_TIMESTAMP)"),
                      {"c": crypto.encrypt("asthma", "users.conditions")})
        self.assertEqual(crypto.key_id_of(raw_value("users", "conditions", 1, eng)), "k1")
        with keys(f"{K2},{K1}"):  # new key first; old one still readable
            self.assertEqual(migrations.reencrypt(eng), 1)
        stored = raw_value("users", "conditions", 1, eng)
        self.assertEqual(crypto.key_id_of(stored), "k2")
        with keys(K2):  # old key can now be removed
            self.assertEqual(crypto.decrypt(stored, "users.conditions"), "asthma")

    def test_migration_encrypts_old_rows_and_is_reversible(self):
        eng = create_engine("sqlite://")
        Base.metadata.create_all(eng, tables=[Base.metadata.tables[t] for t in ("users", "checkins", "symptom_logs")])
        with eng.begin() as c:
            c.execute(text("INSERT INTO users (id, name, email, hashed_password, role, conditions, created_at) "
                           "VALUES (1, 'Old', 'o@x', 'h', 'patient', 'heart failure', CURRENT_TIMESTAMP)"))
            c.execute(text("INSERT INTO checkins (id, patient_id, heart_rate, source, drift_alerted, created_at) "
                           "VALUES (1, 1, 80.0, 'demo', 0, CURRENT_TIMESTAMP)"))
        with keys(K1):
            migrations.upgrade("0005_field_encryption", bind=eng)
            self.assertTrue(crypto.is_encrypted(raw_value("users", "conditions", 1, eng)))
            self.assertTrue(crypto.is_encrypted(raw_value("checkins", "heart_rate", 1, eng)))
            self.assertEqual(migrations.encrypt_all(eng), 0)  # running twice changes nothing
            migrations.downgrade("0005_field_encryption", bind=eng)
        self.assertEqual(raw_value("users", "conditions", 1, eng), "heart failure")
        self.assertEqual(float(raw_value("checkins", "heart_rate", 1, eng)), 80.0)
        self.assertEqual(len(inspect(eng).get_table_names()), 3)  # nothing dropped

    def test_old_plain_rows_still_read(self):
        self.assertEqual(crypto.decrypt("plain old value", "t.c"), "plain old value")

    def test_sensitive_columns_are_covered(self):
        covered = {f"{t.name}.{c.name}" for t, c, _ in migrations.encrypted_columns()}
        for col in ("medications.name", "symptom_logs.description", "messages.content", "checkins.heart_rate",
                    "lab_results.value", "lab_results.notes", "visit_briefs.text", "agent_memories.fact",
                    "user_mfa.secret", "users.conditions", "meals.description"):
            self.assertIn(col, covered)
        # Lookup columns stay plain so queries work.
        for col in ("users.email", "symptom_logs.patient_id", "checkins.created_at"):
            self.assertNotIn(col, covered)


class DataKeyConfig(unittest.TestCase):
    def test_bare_generated_value_is_key_k1(self):
        from backend.config import _data_key_problems
        from backend.utils.crypto import parse_keys

        generated = "Zm9vYmFyYmF6cXV4" * 3 + "+/=="  # shape of a Render-generated base64 value
        self.assertEqual(parse_keys(generated), [("k1", generated)])
        self.assertEqual(parse_keys("k2:" + "n" * 40 + "," + generated), [("k2", "n" * 40), ("k1", generated)])
        self.assertEqual(_data_key_problems(generated, required=True), [])

    STRONG = "x" * 40

    def make(self, **kw):
        base = dict(env="production", jwt_secret=self.STRONG, anthropic_api_key=self.STRONG,
                    gemini_api_key=self.STRONG, data_keys="k1:" + self.STRONG)
        return Settings(_env_file=None, **{**base, **kw})

    def test_production_needs_a_strong_key(self):
        check_secrets(self.make())
        for bad in ("", "k1:short", crypto.DEV_KEYS, "no-colon-here", "k1:" + self.STRONG + ",k1:" + self.STRONG):
            with self.assertRaises(MissingSecretError, msg=bad) as err:
                check_secrets(self.make(data_keys=bad))
            self.assertNotIn(self.STRONG, str(err.exception))


# ---------------------------------------------------------------- item 16
class HttpsOnly(unittest.TestCase):
    def test_database_url_gets_tls(self):
        url = secure_database_url("postgres://u:p@db.example.com:5432/sanadi")
        self.assertIn("sslmode=require", url)
        self.assertTrue(url.startswith("postgresql://"))
        keep = secure_database_url("postgresql://u:p@db.example.com/s?sslmode=verify-full")
        self.assertIn("sslmode=verify-full", keep)
        self.assertNotIn("sslmode", secure_database_url("postgresql://u:p@localhost/s"))
        self.assertEqual(secure_database_url("sqlite:///./shifa.db"), "sqlite:///./shifa.db")

    def test_plain_database_connection_refused(self):
        for mode in ("disable", "allow", "prefer"):
            self.assertTrue(database_tls_problems(f"postgresql://u:p@db.example.com/s?sslmode={mode}"))
        self.assertFalse(database_tls_problems("postgresql://u:p@db.example.com/s"))
        with self.assertRaises(MissingSecretError) as err:
            check_secrets(Settings(_env_file=None, env="production", jwt_secret="x" * 40, required_secrets="",
                                   database_url="postgresql://u:hunter2pass@db.example.com/s?sslmode=disable"))
        self.assertNotIn("hunter2pass", str(err.exception))

    def test_http_redirects_to_https_in_production(self):
        client = TestClient(app, follow_redirects=False)
        with mock.patch.object(settings, "env", "production"):
            r = client.get("/health?x=1", headers={"x-forwarded-proto": "http"})
            self.assertEqual(r.status_code, 308)
            self.assertTrue(r.headers["location"].startswith("https://"))
            self.assertTrue(r.headers["location"].endswith("/health?x=1"))
            self.assertEqual(client.get("/health", headers={"x-forwarded-proto": "https"}).status_code, 200)
        # Development stays on plain http://localhost.
        self.assertEqual(client.get("/health", headers={"x-forwarded-proto": "http"}).status_code, 200)

    def test_hsts_header(self):
        r = TestClient(app).get("/health")
        self.assertIn("max-age=31536000", r.headers["strict-transport-security"])

    def test_vercel_sends_hsts(self):
        import json
        from pathlib import Path

        conf = json.loads((Path(__file__).resolve().parents[2] / "vercel.json").read_text())
        keys_ = {h["key"] for block in conf["headers"] for h in block["headers"]}
        self.assertIn("Strict-Transport-Security", keys_)


# ---------------------------------------------------------------- item 19
# Made-up key shapes, assembled at run time so secret scanners do not flag the file.
FAKE_ANTHROPIC = "sk-" + "ant-" + "api03-" + "x" * 24
FAKE_GOOGLE = "AI" + "za" + "Sy" + "0" * 33


class NoSecretsInLogs(unittest.TestCase):
    def test_redact_patterns(self):
        samples = [
            "Authorization: Bearer abc.def.ghijklmnop",
            "token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJlLXZhbHVl",
            "key=" + FAKE_ANTHROPIC,
            "https://x.googleapis.com/v1?key=" + FAKE_GOOGLE,
            'payload {"password": "a calm evening walk"}',
            "cookie sanadi_refresh=abcd.efgh1234",
            "stored enc:k1:AAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        ]
        for s in samples:
            out = redact(s)
            self.assertIn("[redacted]", out, s)
        self.assertNotIn("sk-ant-api03", redact(samples[2]))
        self.assertNotIn("calm evening", redact(samples[4]))

    def test_configured_secret_values_are_hidden(self):
        with mock.patch.object(settings, "gemini_api_key", "plainlookingvalue123456789"):
            self.assertNotIn("plainlookingvalue", redact("upstream said plainlookingvalue123456789 is bad"))

    def test_tracebacks_are_redacted(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(RedactingFormatter())
        log = logging.getLogger("sanadi.test.redact")
        log.addHandler(handler)
        log.propagate = False
        try:
            try:
                raise RuntimeError("upstream rejected Bearer zzzzzzzzzzzzzzzz")
            except RuntimeError:
                log.exception("call failed with password=hunter2pass")
        finally:
            log.removeHandler(handler)
        text_ = stream.getvalue()
        self.assertIn("Traceback", text_)
        self.assertNotIn("zzzzzzzz", text_)
        self.assertNotIn("hunter2pass", text_)

    def test_no_debug_outside_development(self):
        s = Settings(_env_file=None, env="production", debug=True, jwt_secret="x" * 40, anthropic_api_key="x" * 40,
                     gemini_api_key="x" * 40, data_keys="k1:" + "x" * 40)
        from backend import config
        with mock.patch.object(config, "Settings", return_value=s):
            self.assertFalse(config.get_settings.__wrapped__().debug)  # skip the cache


if __name__ == "__main__":
    unittest.main()
