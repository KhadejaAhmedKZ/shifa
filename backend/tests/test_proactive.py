"""Proactive agent tests: it notices by itself, never acts without approval, never nags.

Run:  .venv/bin/python -m unittest backend.tests.test_proactive
"""
import os
import tempfile
import unittest
from datetime import datetime, timedelta

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_db.name}"
os.environ["SEED_ON_START"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend.agents import proactive  # noqa: E402
from backend.database import SessionLocal  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models import AgentAction, Appointment, Escalation, Notification, User  # noqa: E402
from backend.seed import seed  # noqa: E402

seed()
client = TestClient(app)


def login(email):
    body = client.post("/patients/login", json={"email": email, "password": "demo1234"}).json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


class ProactiveTests(unittest.TestCase):
    def setUp(self):
        self.db = SessionLocal()
        self.db.query(AgentAction).delete()
        self.db.commit()
        self.sara = self.db.query(User).filter_by(email="sara@example.com").one()

    def tearDown(self):
        self.db.close()

    def test_notices_problems_without_being_asked(self):
        made = proactive.scan_patient(self.db, self.sara)
        kinds = {a.kind for a in made}
        self.assertIn("carer_alert", kinds)  # Sara missed doses in the seed
        self.assertTrue(all(a.status == "pending" for a in made))
        note = self.db.query(Notification).filter_by(recipient_id=self.sara.id, title="Sanadi noticed something").first()
        self.assertIsNotNone(note)

    def test_does_nothing_before_approval(self):
        appts = self.db.query(Appointment).count()
        escs = self.db.query(Escalation).count()
        proactive.scan_all(self.db)
        self.assertEqual(self.db.query(Appointment).count(), appts)
        self.assertEqual(self.db.query(Escalation).count(), escs)

    def test_does_not_repeat_itself(self):
        first = proactive.scan_patient(self.db, self.sara)
        self.assertTrue(first)
        self.assertEqual(proactive.scan_patient(self.db, self.sara), [])

    def test_declined_stays_quiet_for_a_week(self):
        for a in proactive.scan_patient(self.db, self.sara):
            a.status, a.decided_at = "declined", datetime.utcnow()
        self.db.commit()
        self.assertEqual(proactive.scan_patient(self.db, self.sara), [])
        later = datetime.utcnow() + timedelta(days=proactive.QUIET_DAYS + 1)
        self.assertTrue(proactive.scan_patient(self.db, self.sara, now=later, notify=False))

    def test_all_good_patient_gets_nothing(self):
        fatima = self.db.query(User).filter_by(email="fatima@example.com").one()
        self.assertEqual(proactive.scan_patient(self.db, fatima), [])

    def test_home_feed_and_approval(self):
        h, me = login("sara@example.com")
        r = client.get(f"/agent/proactive/{me['id']}", headers=h)
        self.assertEqual(r.status_code, 200)
        items = r.json()["suggestions"]
        self.assertTrue(items and all(i["details"]["proactive"] for i in items))
        review = next(i for i in items if i["kind"] == "doctor_review")
        done = client.post(f"/agent/actions/{review['id']}/confirm", headers=h).json()
        self.assertEqual(done["status"], "done")
        left = client.get(f"/agent/proactive/{me['id']}", headers=h).json()["suggestions"]
        self.assertNotIn(review["id"], [i["id"] for i in left])

    def test_others_cannot_see_or_approve(self):
        h, _ = login("ahmed@example.com")
        self.assertEqual(client.get(f"/agent/proactive/{self.sara.id}", headers=h).status_code, 403)
        proactive.scan_patient(self.db, self.sara, notify=False)
        a = self.db.query(AgentAction).filter_by(patient_id=self.sara.id).first()
        hc, _ = login("care@example.com")
        self.assertEqual(client.post(f"/agent/actions/{a.id}/confirm", headers=hc).status_code, 403)


if __name__ == "__main__":
    unittest.main()
