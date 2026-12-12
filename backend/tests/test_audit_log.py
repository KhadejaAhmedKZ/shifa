"""Security plan item 25: append-only audit log without health details."""
import os
import tempfile
import time
import unittest

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from backend import models as m  # noqa: E402
from backend.database import SessionLocal, engine, init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import audit, care_team, patient_service  # noqa: E402

init_db()
PW = "a long quiet afternoon"
client = TestClient(app, base_url="https://testserver")


def register(name, role="patient"):
    email = f"{name.split()[-1].lower()}.{time.time_ns()}@example.com"
    r = client.post("/patients/register", json={"name": name, "email": email, "password": PW, "role": role, "consent": True})
    assert r.status_code == 201, r.text
    return r.json()["id"], email


def sign_in(email):
    return {"Authorization": f"Bearer {client.post('/patients/login', json={'email': email, 'password': PW}).json()['access_token']}"}


def events(**kw):
    db = SessionLocal()
    try:
        return db.query(m.AuditEvent).filter_by(**kw).all()
    finally:
        db.close()


class AuditLog(unittest.TestCase):
    def test_signin_success_and_failure(self):
        uid, email = register("Hamad Mazrouei")
        client.post("/patients/login", json={"email": email, "password": "not the right password"})
        sign_in(email)
        fail = events(event="signin.failure", actor_id=uid)
        self.assertEqual(len(fail), 1)
        self.assertNotIn(email, fail[0].detail)            # email never stored, only a tag
        self.assertTrue(fail[0].detail.startswith("email:"))
        self.assertEqual(len(events(event="signin.success", actor_id=uid)), 1)

    def test_carer_view_export_delete_and_break_glass(self):
        pid, pemail = register("Noor Suwaidi")
        cid, cemail = register("Ali Suwaidi", "caregiver")
        db = SessionLocal()
        patient_service.log_symptom(db, pid, "severe chest pain", 8)
        patient_service.link_caregiver(db, cid, pid, ["symptoms", "medications"])
        doc = m.User(name="Dr Audit", email=f"dra.{time.time_ns()}@example.com", hashed_password="x", role=m.UserRole.provider)
        db.add(doc)
        db.commit()
        care_team.open_break_glass(db, doc, db.get(m.User, pid), "Patient unconscious in ER, no assigned doctor")
        db.close()
        r = client.get(f"/patients/{pid}/medications", headers=sign_in(cemail))
        self.assertEqual(r.status_code, 200, r.text)
        views = events(event="record.view", actor_id=cid, subject_id=pid)
        self.assertEqual(len(views), 1)
        self.assertEqual(len(events(event="breakglass.opened", subject_id=pid)), 1)
        ph = sign_in(pemail)
        client.get("/auth/my-data", headers=ph)
        self.assertEqual(len(events(event="data.export", actor_id=pid)), 1)
        client.post("/auth/delete-account", headers=ph, json={"password": PW, "confirm": "DELETE"})
        self.assertEqual(len(events(event="account.deleted", actor_id=pid)), 1)
        self.assertGreaterEqual(len(events(subject_id=pid)), 3)  # audit survives account deletion
        # No health details or names anywhere in the log.
        db = SessionLocal()
        dump = " ".join(f"{e.event} {e.detail}" for e in db.query(m.AuditEvent).all()).lower()
        db.close()
        for secret in ("chest pain", "unconscious", "noor", "suwaidi", "@example.com"):
            self.assertNotIn(secret, dump)

    def test_append_only_in_app_and_database(self):
        db = SessionLocal()
        audit.record(db, "data.export", actor_id=1)
        db.commit()
        row = db.query(m.AuditEvent).first()
        row.outcome = "changed"
        with self.assertRaises(audit.AppendOnly):
            db.flush()
        db.rollback()
        with self.assertRaises(audit.AppendOnly):
            db.query(m.AuditEvent).delete()
        db.rollback()
        db.close()
        with engine.connect() as conn:  # even raw SQL is refused by the trigger
            with self.assertRaises(Exception):
                conn.execute(text("DELETE FROM audit_events"))
            with self.assertRaises(Exception):
                conn.execute(text("UPDATE audit_events SET outcome='x'"))

    def test_unknown_event_names_refused(self):
        with self.assertRaises(ValueError):
            audit.record(SessionLocal(), "anything.goes")


if __name__ == "__main__":
    unittest.main()
