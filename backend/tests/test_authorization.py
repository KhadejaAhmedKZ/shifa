"""Security plan items 11-15: who can see what.

11 doctors see only assigned patients; break-glass access
12 deny by default: every route has a rule
13 nobody reaches another person's records by changing an id
14 carers see only the categories the patient shared
15 the VitalLens proxy needs sign-in, is rate-limited and size-capped
"""
import os
import re
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.api import checkin_routes  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import SessionLocal, init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend import models as m  # noqa: E402
from backend.services import care_team, patient_service  # noqa: E402
from backend.utils import access  # noqa: E402
from backend.utils.security import hash_password  # noqa: E402

init_db()
PW = "a quiet morning by the sea"
CSRF = {"X-Sanadi-CSRF": "1"}
client = TestClient(app, base_url="https://testserver")


def make_user(role, label):
    db = SessionLocal()
    u = m.User(name=f"Authz {label}", email=f"authz.{label}.{time.time_ns()}@example.com",
               hashed_password=hash_password(PW), role=role)
    db.add(u)
    db.commit()
    db.refresh(u)
    db.close()
    return u


def sign_in(user, b=client):
    r = b.post("/patients/login", json={"email": user.email, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def records_for(patient_id):
    """One record of every kind reachable by its own id, owned by this patient."""
    db = SessionLocal()
    now = datetime.utcnow() + timedelta(days=2)
    med = m.Medication(patient_id=patient_id, name="Test med")
    db.add(med)
    db.flush()
    rows = {
        "appointment_id": m.Appointment(patient_id=patient_id, scheduled_for=now),
        "assessment_id": m.BodyAssessment(patient_id=patient_id, region="knee"),
        "booking_id": m.ExternalBooking(patient_id=patient_id, service_type="Physio", provider="X", scheduled_for=now),
        "delivery_id": m.MedicationDelivery(patient_id=patient_id, medication_name="Test med"),
        "escalation_id": m.Escalation(patient_id=patient_id, raised_by=patient_id, reason="test"),
        "event_id": m.EmergencyEvent(patient_id=patient_id, event_type="fall"),
        "checkin_id": m.CheckIn(patient_id=patient_id),
        "action_id": m.AgentAction(patient_id=patient_id, kind="book", summary="test"),
        "memory_id": m.AgentMemory(patient_id=patient_id, fact="likes tea"),
    }
    db.add_all(rows.values())
    db.commit()
    ids = {k: v.id for k, v in rows.items()}
    ids["medication_id"] = med.id
    db.close()
    return ids


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = make_user(m.UserRole.patient, "a")
        cls.b = make_user(m.UserRole.patient, "b")
        cls.doc = make_user(m.UserRole.provider, "doc")
        cls.doc2 = make_user(m.UserRole.provider, "doc2")
        cls.carer = make_user(m.UserRole.caregiver, "carer")
        db = SessionLocal()
        care_team.assign(db, cls.doc.id, cls.a.id)
        patient_service.link_caregiver(db, cls.carer.id, cls.a.id,
                                       ["medications", "appointments", "symptoms", "safety"])
        db.close()
        cls.a_h, cls.b_h = sign_in(cls.a), sign_in(cls.b)
        cls.doc_h, cls.doc2_h, cls.carer_h = sign_in(cls.doc), sign_in(cls.doc2), sign_in(cls.carer)
        cls.a_ids, cls.b_ids = records_for(cls.a.id), records_for(cls.b.id)

    def set_scopes(self, scopes):
        db = SessionLocal()
        link = db.query(m.CareLink).filter_by(caregiver_id=self.carer.id, patient_id=self.a.id).one()
        link.scopes = ",".join(scopes)
        db.commit()
        db.close()


# ---------------------------------------------------------------- item 11
class DoctorAssignment(Base):
    def test_doctor_sees_only_assigned_patients(self):
        ids = {p["id"] for p in client.get("/providers/patients", headers=self.doc_h).json()}
        self.assertIn(self.a.id, ids)
        self.assertNotIn(self.b.id, ids)
        self.assertEqual(client.get(f"/patients/{self.a.id}/dashboard", headers=self.doc_h).status_code, 200)
        self.assertEqual(client.get(f"/patients/{self.b.id}/dashboard", headers=self.doc_h).status_code, 403)

    def test_unassigned_doctor_sees_nobody(self):
        self.assertEqual(client.get("/providers/patients", headers=self.doc2_h).json(), [])
        self.assertEqual(client.get(f"/patients/{self.a.id}", headers=self.doc2_h).status_code, 403)
        for path in ("/providers/appointments/queue?days=30", "/providers/escalations", "/checkin/drift"):
            rows = client.get(path, headers=self.doc2_h).json()
            self.assertFalse([r for r in rows if r.get("patient_id") in (self.a.id, self.b.id)], path)
        self.assertEqual(client.get("/analytics/population", headers=self.doc2_h).json()["total_patients"], 0)

    def test_queue_and_alerts_show_only_own_patients(self):
        queue = client.get("/providers/appointments/queue?days=30", headers=self.doc_h).json()
        self.assertIn(self.a.id, {q["patient_id"] for q in queue})
        self.assertNotIn(self.b.id, {q["patient_id"] for q in queue})
        esc = client.get("/providers/escalations", headers=self.doc_h).json()
        self.assertNotIn(self.b.id, {e["patient_id"] for e in esc})

    def test_drift_list_is_for_doctors_only(self):
        self.assertEqual(client.get("/checkin/drift", headers=self.a_h).status_code, 403)
        self.assertEqual(client.get("/checkin/drift", headers=self.carer_h).status_code, 403)


class BreakGlass(Base):
    def open(self, headers, reason="Patient collapsed in clinic, records needed urgently"):
        return client.post("/providers/break-glass", headers=headers,
                           json={"patient_email": self.b.email, "reason": reason})

    def test_needs_written_reason(self):
        self.assertEqual(self.open(self.doc2_h, reason="urgent").status_code, 422)
        self.assertEqual(self.open(self.doc2_h, reason="   " * 10 + "short" + "   " * 10).status_code, 422)

    def test_only_doctors(self):
        self.assertEqual(self.open(self.a_h).status_code, 403)
        self.assertEqual(self.open(self.carer_h).status_code, 403)

    def test_opens_logs_notifies_and_expires(self):
        self.assertEqual(client.get(f"/patients/{self.b.id}", headers=self.doc2_h).status_code, 403)
        r = self.open(self.doc2_h)
        self.assertEqual(r.status_code, 201, r.text)
        access_id = r.json()["id"]
        self.assertEqual(client.get(f"/patients/{self.b.id}", headers=self.doc2_h).status_code, 200)
        roster = client.get("/providers/patients", headers=self.doc2_h).json()
        self.assertTrue(next(p for p in roster if p["id"] == self.b.id)["emergency_access"])

        # Logged and visible to the patient, who is notified.
        log = client.get(f"/patients/{self.b.id}/access-log", headers=self.b_h).json()
        self.assertTrue(any("emergency" in e["what"] for e in log))
        team = client.get(f"/patients/{self.b.id}/care-team", headers=self.b_h).json()
        self.assertTrue(team["emergency_access"][0]["active"])
        self.assertIn("collapsed", team["emergency_access"][0]["reason"])
        db = SessionLocal()
        note = db.query(m.Notification).filter_by(recipient_id=self.b.id).order_by(m.Notification.id.desc()).first()
        self.assertIn("Emergency access", note.title)

        # Expires after BREAK_GLASS_HOURS.
        row = db.get(m.BreakGlassAccess, access_id)
        self.assertAlmostEqual((row.expires_at - row.opened_at).total_seconds(), settings.break_glass_hours * 3600, delta=5)
        row.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()
        db.close()
        self.assertEqual(client.get(f"/patients/{self.b.id}", headers=self.doc2_h).status_code, 403)

    def test_can_end_early_and_only_own(self):
        access_id = self.open(self.doc2_h).json()["id"]
        self.assertEqual(client.post(f"/providers/break-glass/{access_id}/end", headers=self.doc_h).status_code, 404)
        self.assertEqual(client.post(f"/providers/break-glass/{access_id}/end", headers=self.doc2_h).status_code, 200)
        self.assertEqual(client.get(f"/patients/{self.b.id}", headers=self.doc2_h).status_code, 403)

    def test_care_team_is_for_the_patient_only(self):
        self.assertEqual(client.get(f"/patients/{self.a.id}/care-team", headers=self.a_h).status_code, 200)
        for h in (self.doc_h, self.carer_h, self.b_h):
            self.assertEqual(client.get(f"/patients/{self.a.id}/care-team", headers=h).status_code, 403)

    def test_tables_reversible(self):
        from sqlalchemy import create_engine, inspect

        from backend import migrations
        from backend.database import Base as DBBase
        eng = create_engine("sqlite://")
        DBBase.metadata.create_all(eng, tables=[DBBase.metadata.tables["users"]])
        migrations.upgrade("0004_care_access", bind=eng)
        self.assertTrue({"care_assignments", "break_glass_access"} <= set(inspect(eng).get_table_names()))
        migrations.downgrade("0004_care_access", bind=eng)
        self.assertEqual(inspect(eng).get_table_names(), ["users"])


# ---------------------------------------------------------------- item 12
API_ROUTES = [r for r in app.routes if isinstance(r, APIRoute)]


class DenyByDefault(unittest.TestCase):
    def test_route_list_is_complete(self):
        """Route-walking tests are only meaningful if app.routes lists every route
        (FastAPI 0.137+ groups included routers; see requirements.txt)."""
        self.assertGreater(len(API_ROUTES), 100)

    def test_every_route_has_a_rule(self):
        missing = sorted({r.path for r in API_ROUTES} - set(access.RULES))
        self.assertEqual(missing, [], "Give these routes a rule in backend/utils/access.py RULES")

    def test_no_rules_for_routes_that_do_not_exist(self):
        paths = {r.path for r in API_ROUTES}
        self.assertEqual(sorted(set(access.RULES) - paths), [])
        self.assertEqual(sorted(set(access.CARER_SCOPES) - paths), [])

    def test_rules_use_known_kinds(self):
        self.assertLessEqual(set(access.RULES.values()),
                             {"public", "self", "patient", "owner", "provider", "carer", "vitals"})
        self.assertLessEqual(set(access.CARER_SCOPES.values()),
                             {"any", "medications", "appointments", "symptoms", "safety"})

    def test_a_route_without_a_rule_is_refused(self):
        def secret():
            return {"leak": True}

        app.add_api_route("/zz-new-route", secret, methods=["GET"])
        try:
            r = TestClient(app).get("/zz-new-route")
            self.assertEqual(r.status_code, 403)
            self.assertNotIn("leak", r.text)
        finally:
            app.router.routes = [x for x in app.router.routes if getattr(x, "path", "") != "/zz-new-route"]

    def test_patient_routes_must_name_a_patient(self):
        h = sign_in(make_user(m.UserRole.patient, "noname"))
        r = client.post("/agent/run", headers=h, json={"message": "hello"})
        self.assertEqual(r.status_code, 400)


# ---------------------------------------------------------------- item 13
def fill(path, ids, patient_id):
    def one(match):
        name = match.group(1)
        if name in ("patient_id", "pid"):
            return str(patient_id)
        return str(ids.get(name, 1))
    return re.sub(r"\{(\w+)\}", one, path)


class NoIdSwapping(Base):
    """Patient A changes an id in the URL or body to reach patient B's records."""

    def call(self, method, url, headers, **kw):
        return client.request(method, url, headers=headers, **kw)

    def test_url_ids(self):
        checked = 0
        for r in API_ROUTES:
            if access.RULES.get(r.path) not in ("patient", "owner") or "{" not in r.path:
                continue
            url = fill(r.path, self.b_ids, self.b.id)
            for method in r.methods:
                body = {"reason": "x", "status": "seen"} if method == "POST" else None
                res = self.call(method, url, self.a_h, json=body)
                self.assertIn(res.status_code, (403, 404), f"{method} {r.path} → {res.status_code}")
                checked += 1
        self.assertGreater(checked, 30)

    def test_body_ids(self):
        checked = 0
        for r in API_ROUTES:
            if access.RULES.get(r.path) not in ("patient", "owner") or "{" in r.path or "POST" not in r.methods:
                continue
            fields = {"patient_id": self.b.id, "medication_id": self.b_ids["medication_id"]}
            if r.path in ("/chat/image", "/meals/image"):
                res = client.post(r.path, headers=self.a_h, data={"patient_id": str(self.b.id), "message": "hi"},
                                  files={"image": ("x.png", b"\x89PNG", "image/png")})
            else:
                res = client.post(r.path, headers=self.a_h, json=fields)
            self.assertIn(res.status_code, (403, 404), f"POST {r.path} → {res.status_code}")
            checked += 1
        self.assertGreater(checked, 15)

    def test_medicine_id_alone_is_traced_to_its_patient(self):
        r = client.post("/medications/log", headers=self.a_h,
                        json={"medication_id": self.b_ids["medication_id"], "taken": True})
        self.assertEqual(r.status_code, 403)
        r = client.post("/medications/log", headers=self.a_h,
                        json={"medication_id": self.a_ids["medication_id"], "taken": True})
        self.assertNotIn(r.status_code, (401, 403))

    def test_cannot_act_as_someone_else(self):
        r = client.post("/chat/assistant", headers=self.carer_h,
                        json={"user_id": self.doc.id, "role": "provider", "message": "hi"})
        self.assertEqual(r.status_code, 403)
        r = client.post("/labs", headers=self.doc_h,
                        json={"patient_id": self.a.id, "provider_id": self.doc2.id, "test_name": "x"})
        self.assertEqual(r.status_code, 403)

    def test_own_records_still_work(self):
        self.assertEqual(client.get(f"/patients/{self.a.id}/dashboard", headers=self.a_h).status_code, 200)
        self.assertEqual(client.get(f"/care-market/patients/{self.a.id}/bookings", headers=self.a_h).status_code, 200)


# ---------------------------------------------------------------- item 14
class CarerScopes(Base):
    def tearDown(self):
        self.set_scopes(["medications", "appointments", "symptoms", "safety"])

    def test_unshared_category_is_refused(self):
        self.set_scopes(["medications"])
        a = self.a.id
        self.assertEqual(client.get(f"/patients/{a}/medications", headers=self.carer_h).status_code, 200)
        for path in (f"/patients/{a}/appointments", f"/care-market/patients/{a}/bookings",
                     f"/monitoring/patients/{a}/events"):
            r = client.get(path, headers=self.carer_h)
            self.assertEqual(r.status_code, 403, path)
            self.assertIn("haven't shared", r.json()["detail"])
        r = client.post("/patients/symptoms", headers=self.carer_h,
                        json={"patient_id": a, "description": "dizzy", "pain_level": 2})
        self.assertEqual(r.status_code, 403)

    def test_checkin_trend_needs_symptoms(self):
        path = f"/checkin/patients/{self.a.id}"
        self.assertEqual(client.get(path, headers=self.carer_h).status_code, 200)
        self.set_scopes(["medications"])
        self.assertEqual(client.get(path, headers=self.carer_h).status_code, 403)

    def test_overview_shows_only_shared_categories(self):
        self.set_scopes(["appointments"])
        o = client.get(f"/caregivers/{self.carer.id}/patients/{self.a.id}/overview", headers=self.carer_h).json()
        self.assertIn("upcoming_appointments", o)
        self.assertNotIn("adherence_rate", o)
        self.assertNotIn("recent_symptoms", o)

    def test_routes_outside_carer_list_are_closed(self):
        for path in (f"/patients/{self.a.id}", f"/patients/{self.a.id}/dashboard", f"/labs/patients/{self.a.id}",
                     f"/meals/patients/{self.a.id}", f"/agent/memory/{self.a.id}", f"/patients/{self.a.id}/access-log"):
            self.assertEqual(client.get(path, headers=self.carer_h).status_code, 403, path)

    def test_carer_cannot_widen_own_access(self):
        self.set_scopes(["medications"])
        r = client.post("/caregivers/link", headers=self.carer_h,
                        json={"caregiver_id": self.carer.id, "patient_id": self.a.id,
                              "scopes": ["medications", "appointments", "symptoms", "safety"]})
        self.assertEqual(r.status_code, 403)
        db = SessionLocal()
        self.assertEqual(access.carer_scopes(db, self.carer.id, self.a.id), {"medications"})
        db.close()

    def test_unlinked_patient_is_refused(self):
        self.assertEqual(client.get(f"/patients/{self.b.id}/medications", headers=self.carer_h).status_code, 403)

    def test_ai_guide_leaves_out_unshared_symptoms(self):
        from backend.ai.llm import ai

        db = SessionLocal()
        patient_service.log_symptom(db, self.a.id, "sharp chest twinge at night", 6)
        db.close()
        url = f"/caregivers/{self.carer.id}/patients/{self.a.id}/education"
        prompts = []

        async def fake_generate(prompt, **kw):
            prompts.append(prompt)
            return "guide"

        with mock.patch.object(ai, "generate", side_effect=fake_generate):
            self.assertEqual(client.get(url, headers=self.carer_h).status_code, 200)
            self.set_scopes(["medications"])
            self.assertEqual(client.get(url, headers=self.carer_h).status_code, 200)
        self.assertIn("chest twinge", prompts[0])
        self.assertNotIn("chest twinge", prompts[1])


# ---------------------------------------------------------------- item 15
class FakeUpstream:
    status_code = 200
    content = b'{"ok": true}'
    headers = {"content-type": "application/json"}


class VitalsProxy(Base):
    def setUp(self):
        checkin_routes._calls.clear()
        self.patches = [mock.patch.object(settings, "vitallens_api_key", "test-key-not-real"),
                        mock.patch.object(checkin_routes.requests, "request", return_value=FakeUpstream())]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_needs_sign_in(self):
        anon = TestClient(app, base_url="https://testserver")
        self.assertEqual(anon.post("/checkin/vitallens/stream", content=b"x").status_code, 401)
        self.assertEqual(anon.get("/checkin/vitallens/resolve-model").status_code, 401)
        self.assertEqual(client.post("/checkin/vitallens/stream", headers=self.a_h, content=b"x").status_code, 200)

    def test_scan_pass_cookie(self):
        b = TestClient(app, base_url="https://testserver")
        h = sign_in(self.a, b)
        r = b.post("/checkin/scan-pass", headers=h)
        cookie = r.headers["set-cookie"].lower()
        for flag in ("httponly", "secure", "samesite=strict", "max-age=600"):
            self.assertIn(flag, cookie)
        # The camera library sends only the cookie.
        self.assertEqual(b.post("/checkin/vitallens/stream", content=b"x").status_code, 200)
        # The pass is not a sign-in token for anything else.
        self.assertEqual(b.get(f"/patients/{self.a.id}").status_code, 401)
        # Signing out ends the pass too.
        b.post("/auth/logout", headers=CSRF)
        self.assertEqual(b.post("/checkin/vitallens/stream", content=b"x").status_code, 401)

    def test_rate_limit(self):
        with mock.patch.object(settings, "vitals_requests_per_minute", 3):
            codes = [client.post("/checkin/vitallens/stream", headers=self.a_h, content=b"x").status_code
                     for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])

    def test_upload_size_cap(self):
        with mock.patch.object(settings, "vitals_max_upload_mb", 1):
            big = b"x" * (1024 * 1024 + 1)
            self.assertEqual(client.post("/checkin/vitallens/file", headers=self.a_h, content=big).status_code, 413)
            self.assertEqual(client.post("/checkin/vitallens/file", headers=self.a_h, content=b"x" * 1000).status_code, 200)


if __name__ == "__main__":
    unittest.main()
