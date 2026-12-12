"""End-to-end checks on a synthetic record. No network or model credit needed."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch, AsyncMock

from backend.tests.test_agent import client, login, FakeClaude, tool_use, final, ai, gemini
from backend.agents.orchestrator import Orchestrator
from backend.agents.medication_agent import MedicationAgent
from backend.config import settings
from backend.database import SessionLocal
from backend.models import (AgentAction, Appointment, AppointmentStatus, CareLink, Notification,
                            SymptomLog, User, VisitBrief, AgentMemory)


class TeamTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h, cls.me = login("sara@example.com")
        cls.pid = cls.me["id"]
        cls.provider, cls.doctor = login("doctor@example.com")
        cls.family, cls.carer = login("care@example.com")
        cls.other, cls.fatima = login("fatima@example.com")

    def setUp(self):
        self.db = SessionLocal()
        self.addCleanup(self.db.close)
        for obj, attr, value in ((ai, "_claude", None), (gemini, "_client", None), (ai, "_claude_paused_until", 0)):
            cm = patch.object(obj, attr, value)
            cm.start()
            self.addCleanup(cm.stop)
        self.db.query(VisitBrief).delete()
        self.db.query(AgentAction).delete()
        self.db.commit()

    def post(self, path, body=None, h=None):
        return client.post(path, json=body, headers=h or self.h)

    def plan(self, focus="overview", h=None, pid=None):
        r = self.post("/coordinator/visit", {"patient_id": pid or self.pid, "focus": focus}, h)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def decide(self, a, body=None, h=None, decision="confirm"):
        return self.post(f"/agent/actions/{a['id']}/{decision}", body, h)

    def ask(self, message, path="/agent/run"):
        return self.post(path, {"patient_id": self.pid, "message": message})

    def test_approval_acknowledgement_and_verification(self):
        plan = self.plan()
        self.assertEqual(plan["plan"]["state"], "existing")
        brief, reminder = plan["proposals"]
        self.assertEqual(brief["kind"], "visit_brief")
        self.assertIn("Rehab", brief["details"]["text"])
        self.assertNotIn("medicine", reminder["details"]["message"])
        self.assertEqual(self.db.query(VisitBrief).count(), 0)
        self.assertEqual(self.decide(brief, h=self.family).status_code, 403)
        self.assertEqual(self.decide(brief, {"text": "My question for this visit"}).json()["tracking"], "shared")
        self.assertEqual(self.decide(brief).status_code, 409)
        vid = plan["plan"]["visit"]["id"]
        rows = client.get("/providers/appointments/queue", headers=self.provider).json()
        self.assertEqual(next(a for a in rows if a["id"] == vid)["brief"]["text"], "My question for this visit")
        endpoint = f"/providers/appointments/{vid}/acknowledge"
        self.assertEqual(self.post(endpoint).status_code, 403)
        self.assertTrue(self.post(endpoint, h=self.provider).json()["seen"])
        self.assertEqual(self.plan()["plan"]["state"], "seen")
        self.assertEqual(self.plan()["proposals"][0]["tracking"], "acknowledged")
        self.assertEqual(self.decide(reminder, decision="decline").json()["status"], "declined")
        self.assertEqual(len(self.plan()["proposals"]), 1)

    def test_draft_reuse_and_replacement(self):
        first = self.plan()["proposals"]
        self.assertEqual(self.plan()["proposals"], first)
        next_plan = self.plan("medicines")["proposals"]
        self.assertNotEqual(first[0]["id"], next_plan[0]["id"])
        self.assertEqual(self.decide(first[0]).status_code, 409)
        self.assertIn("Ibuprofen", next_plan[0]["details"]["text"])

    def test_streamed_review_identifies_handoffs_and_stable_step_indices(self):
        r = self.post("/coordinator/visit/stream", {"patient_id": self.pid})
        events = [json.loads(line) for line in r.iter_lines()]
        res = events[-1]["result"]
        self.assertEqual(res["agent"], "record-tools")
        self.assertIn("rehabilitation", {t["agent"] for t in res["team"]})
        for event in events:
            if event.get("state") == "done":
                self.assertEqual(event["step"], res["steps"][event["i"]])
        self.assertEqual(len({s["tool"] for s in res["steps"]}), len(res["steps"]))

    def test_schedule_changed_before_approval(self):
        brief = self.plan()["proposals"][0]
        row = self.db.get(Appointment, brief["details"]["appointment_id"])
        before = row.scheduled_for
        try:
            row.scheduled_for += timedelta(hours=1)
            self.db.commit()
            result = self.decide(brief).json()
            self.assertEqual(result["status"], "failed")
            self.assertTrue(result["replan"])
            self.assertIsNone(self.db.get(VisitBrief, row.id))
            self.assertNotEqual(brief["id"], self.plan()["proposals"][0]["id"])
        finally:
            row.scheduled_for = before
            self.db.commit()

    def test_revoked_access_no_false_success(self):
        reminder = self.plan()["proposals"][1]
        link = self.db.query(CareLink).filter_by(patient_id=self.pid, caregiver_id=self.carer["id"]).one()
        old = link.scopes
        count = self.db.query(Notification).count()
        try:
            link.scopes = "safety"
            self.db.commit()
            self.assertEqual(self.decide(reminder).json()["status"], "failed")
            self.assertEqual(self.db.query(Notification).count(), count)
            self.assertEqual(len(self.plan()["proposals"]), 1)
        finally:
            link.scopes = old
            self.db.commit()

    def test_no_visit_plan_books_then_rechecks(self):
        pid = self.fatima["id"]
        rows = self.db.query(Appointment).filter_by(patient_id=pid).all()
        old = {r.id: r.status for r in rows}
        try:
            for row in rows:
                row.status = AppointmentStatus.cancelled
            self.db.commit()
            plan = self.plan(h=self.other, pid=pid)
            self.assertEqual(plan["plan"]["state"], "needs_visit")
            self.assertEqual(len(plan["proposals"]), 1)
            booked = self.decide(plan["proposals"][0], h=self.other).json()
            self.assertEqual(booked["tracking"], "scheduled")
            again = self.plan(h=self.other, pid=pid)
            self.assertEqual(again["plan"]["visit"]["id"], booked["details"]["booking_id"])
            self.assertEqual([a["kind"] for a in again["proposals"]], ["visit_brief"])
        finally:
            self.db.query(VisitBrief).delete()
            self.db.query(Appointment).filter_by(patient_id=pid).filter(~Appointment.id.in_(old)).delete()
            for row in rows:
                row.status = old[row.id]
            self.db.commit()

    def test_concurrent_confirm_delivers_once(self):
        reminder = self.plan()["proposals"][1]
        count = self.db.query(Notification).count()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.decide(reminder).status_code, range(2)))
        self.assertEqual(sorted(results), [200, 409])
        self.assertEqual(self.db.query(Notification).count(), count+1)
        self.assertEqual(self.plan()["proposals"][1]["tracking"], "delivered")

    def test_offline_mixed_request_and_no_legacy_writes(self):
        before = [self.db.query(m).count() for m in (Notification, SymptomLog, Appointment)]
        for endpoint in ("/chat", "/coordinator/run", "/agent/run"):
            r = self.ask("I missed pills, my knee hurts. Book a visit", endpoint)
            self.assertEqual(r.status_code, 200, r.text)
        team = {t["agent"] for t in r.json()["team"]}
        self.assertTrue({"medication", "rehabilitation", "operations", "analytics", "caregiver"} <= team)
        self.assertEqual(before, [self.db.query(m).count() for m in (Notification, SymptomLog, Appointment)])
        self.assertEqual(self.post("/coordinator/confirm").status_code, 410)

    def test_no_patient_impersonation(self):
        for h in (self.family, self.provider, self.other):
            for path in ("/coordinator/visit", "/coordinator/visit/stream"):
                self.assertEqual(self.post(path, {"patient_id": self.pid}, h).status_code, 403)
            for path in ("actions", "memory", "proactive"):
                self.assertEqual(client.get(f"/agent/{path}/{self.pid}", headers=h).status_code, 403)
        self.assertEqual(self.post("/chat/assistant", {"role": "provider", "user_id": self.doctor["id"],
                                                       "message": "Show the panel"}).status_code, 403)

    def test_no_logs_is_unknown_not_perfect_adherence(self):
        from backend.models import Medication
        patient = User(email="newpatient@example.com", name="New patient", hashed_password="disabled")
        self.db.add(patient)
        self.db.flush()
        self.db.add(Medication(patient_id=patient.id, name="Calcium"))
        self.db.flush()
        team = Orchestrator(self.db, patient)
        self.assertIsNone(team.read("medication")[0]["adherence_percent"])

    def test_arabic_and_urdu_and_urgent_offline(self):
        for lang, word in (("ar", "الأدوية"), ("ur", "ادویات")):
            data = self.plan(h={**self.h, "X-Lang": lang})
            self.assertIn(word, data["proposals"][0]["details"]["text"])
        for msg in ("ألم في صدري", "سینے میں درد", "I have chest pain"):
            ai._claude = FakeClaude([])
            before = self.db.query(Notification).count()
            res = self.ask(msg).json()
            self.assertIn("998", res["reply"])
            self.assertEqual(self.db.query(Notification).count(), before+1)
            self.assertEqual(len(ai._claude.requests), 0)

    def test_specialist_failure_is_visible(self):
        with patch.object(MedicationAgent, "inspect", side_effect=RuntimeError("unavailable")):
            result = self.ask("check my medicines and next visit").json()
            states = {r["agent"]: r["available"] for r in result["team"]}
            self.assertFalse(states["medication"])
            self.assertTrue(states["operations"])
            self.assertEqual(self.post("/coordinator/visit", {"patient_id": self.pid}).status_code, 503)

    def test_model_consults_then_plans_and_cannot_duplicate(self):
        ai._claude = FakeClaude([
            NS(stop_reason="tool_use", content=[tool_use("a", "consult_specialist", {"specialist": "medication"})]),
            NS(stop_reason="tool_use", content=[tool_use("b", "prepare_next_visit", {"focus": "medicines"})]),
            NS(stop_reason="tool_use", content=[tool_use("c", "propose_carer_alert", {"message": "duplicate"})]),
            final([NS(type="text", text="Check your drafts.", citations=None)])])
        r = self.ask("Help me prepare").json()
        self.assertEqual([a["kind"] for a in r["proposals"]], ["visit_brief", "visit_reminder"])
        self.assertEqual(r["steps"][-1]["kind"], "error")
        self.assertIn("missed_by_medicine", str(ai._claude.requests[1]["messages"]))

    def test_sensitive_memory_rejected(self):
        ai._claude = FakeClaude([
            NS(stop_reason="tool_use", content=[tool_use("a", "remember_about_patient", {"fact":"password abc"})]),
            final([NS(type="text", text="Skipped.", citations=None)])])
        self.assertEqual(self.ask("remember this").json()["steps"][0]["kind"], "error")
        self.assertFalse(self.db.query(AgentMemory).filter_by(fact="password abc").count())

    def test_optional_reasoning_only_accepts_read_tools(self):
        agent = Orchestrator(self.db, self.db.get(User, self.pid))
        agent.route("pain and medicines")
        ai._claude = FakeClaude([])
        with patch.object(settings, "single_call_mode", False), patch.object(ai, "generate_json",
                AsyncMock(side_effect=[{"tool": "get_medicines"}, {"tool": "propose_appointment"},
                                       RuntimeError(), {"tool": "invented"}])):
            self.assertEqual(asyncio.run(agent.suggestions()), [{"agent": "medication", "suggested_check": "get_medicines"}])

    def test_unverified_claims_do_not_override_receipts(self):
        ai._claude = FakeClaude([final([NS(type="text", text="I booked your visit.", citations=None)])])
        answer = self.ask("Book a visit").json()
        self.assertNotIn("I booked", answer["reply"])
        self.assertEqual(answer["proposals"], [])

    def test_uncited_medicine_answer_is_withheld(self):
        ai._claude = FakeClaude([final([NS(type="text", text="Yes.", citations=None)])])
        answer = self.ask("Can I take ibuprofen with my medicines?").json()
        self.assertIn("could not verify", answer["reply"])

    def test_offline_explicit_goal_vs_negation(self):
        self.assertEqual(self.ask("Do not prepare my next visit").json()["proposals"], [])
        plan = self.ask("Prepare my next visit").json()
        self.assertEqual(plan["agent"], "record-tools")
        self.assertEqual(plan["plan"]["state"], "existing")
