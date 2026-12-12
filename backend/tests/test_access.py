"""Access-control tests: who may see whose records.

Run:  .venv/bin/python -m unittest backend.tests.test_access
"""
import os
import tempfile
import unittest

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_db.name}"
os.environ["SEED_ON_START"] = "false"
os.environ["PROVIDER_INVITE_CODE"] = "clinic-secret-42"

from fastapi.testclient import TestClient  # noqa: E402

from backend.main import app  # noqa: E402
from backend.seed import seed  # noqa: E402

seed()
client = TestClient(app)


def login(email, password="demo1234"):
    r = client.post("/patients/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


class AccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sara_h, cls.sara = login("sara@example.com")
        cls.care_h, cls.care = login("care@example.com")
        cls.doc_h, cls.doc = login("doctor@example.com")
        # another patient, not linked to the carer
        pts = client.get("/providers/patients", headers=cls.doc_h).json()
        cls.other_id = next(p["id"] for p in pts if p["id"] != cls.sara["id"])

    def test_no_token_is_refused(self):
        self.assertEqual(client.get(f"/patients/{self.sara['id']}").status_code, 401)
        self.assertEqual(client.get(f"/patients/{self.sara['id']}", headers={"Authorization": "Bearer junk"}).status_code, 401)

    def test_public_pages_still_open(self):
        self.assertEqual(client.get("/health").status_code, 200)
        self.assertEqual(client.get("/checkin/config").status_code, 200)

    def test_patient_sees_only_own_record(self):
        self.assertEqual(client.get(f"/patients/{self.sara['id']}/dashboard", headers=self.sara_h).status_code, 200)
        self.assertEqual(client.get(f"/patients/{self.other_id}/dashboard", headers=self.sara_h).status_code, 403)
        # body ids are checked too
        r = client.post("/patients/symptoms", headers=self.sara_h,
                        json={"patient_id": self.other_id, "description": "x", "pain_level": 2})
        self.assertEqual(r.status_code, 403)

    def test_patient_cannot_use_doctor_area(self):
        self.assertEqual(client.get("/providers/patients", headers=self.sara_h).status_code, 403)
        self.assertEqual(client.get("/analytics/population", headers=self.care_h).status_code, 403)

    def test_carer_sees_only_linked_patients(self):
        cid = self.care["id"]
        self.assertEqual(client.get(f"/caregivers/{cid}/patients/{self.sara['id']}/overview", headers=self.care_h).status_code, 200)
        self.assertEqual(client.get(f"/caregivers/{cid}/patients/{self.other_id}/overview", headers=self.care_h).status_code, 403)
        # cannot act as another carer
        self.assertEqual(client.get(f"/caregivers/{cid + 999}/notifications", headers=self.care_h).status_code, 403)
        # cannot grant themselves access
        r = client.post("/caregivers/link", headers=self.care_h,
                        json={"caregiver_id": cid, "patient_id": self.sara["id"], "scopes": ["medications"]})
        self.assertEqual(r.status_code, 403)
        mine = client.get(f"/caregivers/{cid}/patients", headers=self.care_h).json()
        self.assertEqual([p["id"] for p in mine], [self.sara["id"]])

    def test_invite_code_flow_and_revoke(self):
        # Another patient invites the carer
        other = client.post("/patients/register", json={"consent": True, 
            "name": "Mona Test", "email": "mona.test@example.com", "password": "quiet garden morning"})
        self.assertEqual(other.status_code, 201, other.text)
        mona_h, mona = login("mona.test@example.com", "quiet garden morning")
        inv = client.post(f"/patients/{mona['id']}/carer-invites", headers=mona_h, json={"scopes": ["medications"]})
        self.assertEqual(inv.status_code, 201)
        code = inv.json()["code"]
        # a carer can't create invites for someone else
        self.assertEqual(client.post(f"/patients/{mona['id']}/carer-invites", headers=self.care_h, json={}).status_code, 403)
        r = client.post("/caregivers/join", headers=self.care_h, json={"code": code})
        self.assertEqual(r.status_code, 201, r.text)
        # one-time code
        self.assertEqual(client.post("/caregivers/join", headers=self.care_h, json={"code": code}).status_code, 404)
        cid = self.care["id"]
        self.assertEqual(client.get(f"/caregivers/{cid}/patients/{mona['id']}/overview", headers=self.care_h).status_code, 200)
        # the carer's visit shows in Mona's access log
        log = client.get(f"/patients/{mona['id']}/access-log", headers=mona_h).json()
        self.assertTrue(any(e["role"] == "caregiver" for e in log))
        # Mona removes the carer → access gone
        self.assertEqual(client.delete(f"/patients/{mona['id']}/carers/{cid}", headers=mona_h).status_code, 200)
        self.assertEqual(client.get(f"/caregivers/{cid}/patients/{mona['id']}/overview", headers=self.care_h).status_code, 403)

    def test_doctor_can_see_patients_and_is_logged(self):
        self.assertEqual(client.get(f"/patients/{self.sara['id']}/dashboard", headers=self.doc_h).status_code, 200)
        log = client.get(f"/patients/{self.sara['id']}/access-log", headers=self.sara_h).json()
        self.assertTrue(any(e["role"] == "provider" for e in log))

    def test_records_by_their_own_id_are_checked(self):
        appts = client.get(f"/patients/{self.sara['id']}/dashboard", headers=self.sara_h).json()["appointments"]
        if appts:
            other_h, _ = login("mona.test@example.com", "quiet garden morning") if client.post("/patients/login", json={"email": "mona.test@example.com", "password": "quiet garden morning"}).status_code == 200 else (None, None)
            if other_h:
                r = client.delete(f"/appointments/{appts[0]['id']}", headers=other_h)
                self.assertEqual(r.status_code, 403)


class SignInSafetyTests(unittest.TestCase):
    def test_weak_password_rejected(self):
        r = client.post("/patients/register", json={"consent": True, "name": "Weak Pw", "email": "weak@example.com", "password": "short"})
        self.assertEqual(r.status_code, 422)

    def test_doctor_signup_needs_invite_code(self):
        base = {"consent": True, "name": "Dr New", "email": "drnew@example.com", "password": "clinic window sunrise", "role": "provider"}
        self.assertEqual(client.post("/patients/register", json=base).status_code, 403)
        ok = client.post("/patients/register", json={"consent": True, **base, "invite_code": "clinic-secret-42"})
        self.assertEqual(ok.status_code, 201, ok.text)

    def test_lockout_after_repeated_failures(self):
        client.post("/patients/register", json={"consent": True, "name": "Lock Me", "email": "lock@example.com", "password": "locked river stones"})
        for _ in range(5):
            self.assertEqual(client.post("/patients/login", json={"email": "lock@example.com", "password": "wrong1234"}).status_code, 401)
        r = client.post("/patients/login", json={"email": "lock@example.com", "password": "locked river stones"})
        self.assertEqual(r.status_code, 429)

    def test_security_headers(self):
        r = client.get("/health")
        self.assertEqual(r.headers.get("x-frame-options"), "DENY")
        self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")


if __name__ == "__main__":
    unittest.main()
