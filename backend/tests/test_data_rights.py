"""Security plan items 22 (consent, download, delete) and 23 (retention)."""
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

from fastapi.testclient import TestClient  # noqa: E402

from backend import models as m  # noqa: E402
from backend.database import SessionLocal, init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import medication_service, patient_service, retention  # noqa: E402

init_db()
PW = "a long quiet afternoon"
client = TestClient(app, base_url="https://testserver")


def register(name, role="patient"):
    email = f"{name.split()[-1].lower()}.{time.time_ns()}@example.com"
    r = client.post("/patients/register", json={"name": name, "email": email, "password": PW, "role": role, "consent": True})
    assert r.status_code == 201, r.text
    t = client.post("/patients/login", json={"email": email, "password": PW}).json()["access_token"]
    return r.json()["id"], email, {"Authorization": f"Bearer {t}"}


def count(model, **kw):
    db = SessionLocal()
    try:
        return db.query(model).filter_by(**kw).count()
    finally:
        db.close()


class Consent(unittest.TestCase):
    def test_sign_up_needs_consent(self):
        body = {"name": "No Consent", "email": f"nc.{time.time_ns()}@example.com", "password": PW}
        self.assertEqual(client.post("/patients/register", json=body).status_code, 422)
        self.assertEqual(client.post("/patients/register", json={**body, "consent": False}).status_code, 422)
        r = client.post("/patients/register", json={**body, "consent": True})
        self.assertEqual(r.status_code, 201)
        db = SessionLocal()
        row = db.query(m.Consent).filter_by(user_id=r.json()["id"]).one()
        self.assertIn("Anthropic", row.ai_providers)
        self.assertIn("Google", row.ai_providers)
        db.close()


class DownloadAndDelete(unittest.TestCase):
    def setUp(self):
        self.pid, self.email, self.h = register("Aisha Rashed")
        self.cid, _, self.ch = register("Khalid Rashed", "caregiver")
        self.other, _, _ = register("Salem Nuaimi")
        db = SessionLocal()
        med = medication_service.add_medication(db, self.pid, "Metformin", "500 mg", "08:00")
        db.add(m.MedicationLog(medication_id=med.id, taken=True))
        medication_service.add_medication(db, self.other, "Warfarin", "5 mg", "20:00")
        patient_service.log_symptom(db, self.pid, "knee pain after walking", 3)
        patient_service.link_caregiver(db, self.cid, self.pid, ["medications"])
        db.add(m.Message(patient_id=self.pid, role="user", content="hello"))
        db.commit()
        db.close()

    def test_download_has_my_data_readable_and_no_one_elses(self):
        r = client.get("/auth/my-data", headers=self.h)
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers["content-disposition"])
        text = r.text
        for mine in ("Metformin", "knee pain after walking", self.email, "hello"):
            self.assertIn(mine, text)
        self.assertIn("medication_logs", r.json())  # rows hanging off my rows too
        self.assertNotIn("Warfarin", text)
        self.assertNotIn("enc:", text)              # decrypted for the person
        for secret in ("hashed_password", "token_hash", "refresh_hash"):
            self.assertNotIn(secret, text)

    def test_delete_needs_password_and_word(self):
        self.assertEqual(client.post("/auth/delete-account", headers=self.h,
                                     json={"password": "wrong one entirely", "confirm": "DELETE"}).status_code, 403)
        self.assertEqual(client.post("/auth/delete-account", headers=self.h,
                                     json={"password": PW, "confirm": "yes"}).status_code, 400)
        self.assertEqual(count(m.User, id=self.pid), 1)

    def test_patient_delete_removes_everything(self):
        r = client.post("/auth/delete-account", headers=self.h, json={"password": PW, "confirm": "DELETE"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["account"], "deleted")
        self.assertEqual(count(m.User, id=self.pid), 0)
        for model in (m.Medication, m.SymptomLog, m.Message, m.CareLink, m.Consent):
            key = "user_id" if model is m.Consent else "patient_id"
            self.assertEqual(count(model, **{key: self.pid}), 0, model.__name__)
        self.assertEqual(count(m.UserSession, user_id=self.pid), 0)
        self.assertEqual(client.get("/auth/my-data", headers=self.h).status_code, 401)  # signed out everywhere
        self.assertEqual(count(m.Medication, patient_id=self.other), 1)                  # others untouched
        self.assertEqual(count(m.User, id=self.cid), 1)                                  # carer keeps their account

    def test_carer_delete_unlinks_and_anonymises(self):
        r = client.post("/auth/delete-account", headers=self.ch, json={"password": PW, "confirm": "DELETE"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(count(m.CareLink, caregiver_id=self.cid), 0)
        db = SessionLocal()
        u = db.get(m.User, self.cid)
        self.assertEqual(u.name, "Former carer")
        self.assertTrue(u.email.endswith("@deleted.invalid"))
        db.close()
        self.assertEqual(count(m.Medication, patient_id=self.pid), 1)  # patient's record untouched

    def test_doctor_cannot_self_delete(self):
        from backend.services import account_service

        db = SessionLocal()
        doc = m.User(name="Dr Test", email=f"doc.{time.time_ns()}@example.com", hashed_password="x", role=m.UserRole.provider)
        db.add(doc)
        db.commit()
        with self.assertRaises(PermissionError):
            account_service.delete_account(db, doc)
        db.close()


class Retention(unittest.TestCase):
    def test_expired_rows_go_recent_rows_stay(self):
        pid, _, _ = register("Mona Kaabi")
        old, new = datetime.utcnow() - timedelta(days=400), datetime.utcnow() - timedelta(days=5)
        older = datetime.utcnow() - timedelta(days=800)
        db = SessionLocal()
        db.add_all([
            m.Message(patient_id=pid, role="user", content="old chat", created_at=old),
            m.Message(patient_id=pid, role="user", content="new chat", created_at=new),
            m.Notification(recipient_id=pid, title="old", body="old", created_at=old),
            m.CheckIn(patient_id=pid, heart_rate=70.0, source="camera", drift_alerted=False, created_at=older),
            m.CheckIn(patient_id=pid, heart_rate=72.0, source="camera", drift_alerted=False, created_at=old),
            m.Medication(patient_id=pid, name="Aspirin", dosage="75 mg", schedule="08:00"),
        ])
        db.commit()
        dry = retention.sweep(db)  # counts only
        self.assertGreaterEqual(dry["chat history"], 1)
        self.assertEqual(count(m.Message, patient_id=pid), 2)
        retention.sweep(db, apply=True)
        db.close()
        self.assertEqual(count(m.Message, patient_id=pid), 1)        # 90-day chat rule
        self.assertEqual(count(m.Notification, recipient_id=pid), 0)  # 90-day rule
        self.assertEqual(count(m.CheckIn, patient_id=pid), 1)         # 2-year readings rule
        self.assertEqual(count(m.Medication, patient_id=pid), 1)      # clinical record kept

    def test_periods_match_policy(self):
        days = {r.name: r.days for r in retention.rules()}
        self.assertEqual(days["chat history"], 90)
        self.assertEqual(days["check-in readings"], 730)
        self.assertGreaterEqual(days["record-view log"], 2190)

    def test_job_is_started_with_the_app(self):
        import inspect

        from backend import main
        self.assertIn("retention.run_forever", inspect.getsource(main.lifespan))


if __name__ == "__main__":
    unittest.main()
