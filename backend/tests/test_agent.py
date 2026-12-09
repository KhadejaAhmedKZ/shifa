"""Care agent tests: a fake Claude drives the real tool loop.

Run:  .venv/bin/python -m unittest backend.tests.test_agent
"""
import os
import tempfile
import unittest
from types import SimpleNamespace as NS

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_db.name}"
os.environ["SEED_ON_START"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from backend.ai import knowledge  # noqa: E402
from backend.ai.llm import ai  # noqa: E402
from backend.main import app  # noqa: E402
from backend.seed import seed  # noqa: E402

seed()
client = TestClient(app)


def login(email):
    r = client.post("/patients/login", json={"email": email, "password": "demo1234"})
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def tool_use(id_, name, inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


class FakeClaude:
    """Plays back scripted turns and records every request."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.requests = []
        self.beta = NS(messages=NS(create=self._create))

    async def _create(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})  # snapshot
        return self.turns.pop(0)


def final(text_blocks):
    return NS(stop_reason="end_turn", content=text_blocks)


class KnowledgeTests(unittest.TestCase):
    def test_finds_the_right_source(self):
        self.assertEqual(knowledge.search("I fell and can't get up")[0].id, "nhs-falls")
        self.assertEqual(knowledge.search("ibuprofen with warfarin")[0].id, "nhs-ibuprofen")
        self.assertEqual(knowledge.search("when can I drive after knee replacement")[0].id, "nhs-knee-recovery")
        self.assertEqual(knowledge.search("quantum physics"), [])

    def test_search_result_blocks_cite(self):
        block = knowledge.as_search_results(knowledge.search("blood pressure"))[0]
        self.assertEqual(block["type"], "search_result")
        self.assertTrue(block["source"].startswith("https://"))
        self.assertTrue(block["citations"]["enabled"])
        self.assertTrue(all(c["type"] == "text" for c in block["content"]))

    def test_every_entry_has_a_real_source(self):
        _, entries = knowledge.library()
        for e in entries:
            self.assertRegex(e.source, r"^https://www\.(who\.int|nhs\.uk|heart\.org)/")
            self.assertTrue(e.passages)


class AgentLoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sara_h, cls.sara = login("sara@example.com")
        cls.care_h, _ = login("care@example.com")
        cls.doc_h, _ = login("doctor@example.com")
        pts = client.get("/providers/patients", headers=cls.doc_h).json()
        cls.other_id = next(p["id"] for p in pts if p["id"] != cls.sara["id"])

    def setUp(self):
        self._real = ai._claude

    def tearDown(self):
        ai._claude = self._real

    def run_agent(self, turns, message="How am I doing?"):
        fake = FakeClaude(turns)
        ai._claude = fake
        r = client.post("/agent/run", headers=self.sara_h, json={"patient_id": self.sara["id"], "message": message})
        return r, fake

    def test_reads_record_searches_and_cites(self):
        cite = NS(type="search_result_location", source="https://www.nhs.uk/medicines/ibuprofen-for-adults/",
                  title="Ibuprofen — NHS", cited_text="Take ibuprofen with or after food.")
        r, fake = self.run_agent([
            NS(stop_reason="tool_use", content=[
                tool_use("t1", "get_medicines", {}),
                tool_use("t2", "search_medical_guidance", {"query": "ibuprofen blood thinner"}),
            ]),
            final([NS(type="text", text="Take it with food.", citations=[cite]),
                   NS(type="text", text=" Ask your pharmacist first.", citations=None)]),
        ], "Can I take ibuprofen?")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual([s["tool"] for s in body["steps"]], ["get_medicines", "search_medical_guidance"])
        self.assertIn("[1]", body["reply"])
        self.assertEqual(body["sources"][0]["url"], "https://www.nhs.uk/medicines/ibuprofen-for-adults/")
        # both tool results came back in ONE user message, search as search_result blocks
        results = fake.requests[1]["messages"][-1]
        self.assertEqual(results["role"], "user")
        self.assertEqual(len(results["content"]), 2)
        self.assertEqual(results["content"][1]["content"][0]["type"], "search_result")
        self.assertTrue(all(t["strict"] for t in fake.requests[0]["tools"]))

    def test_changes_wait_for_patient_approval(self):
        r, _ = self.run_agent([
            NS(stop_reason="tool_use", content=[tool_use("t1", "propose_appointment", {
                "department": "Orthopaedics", "datetime": "2099-01-05T10:30", "reason": "Knee pain rising"})]),
            final([NS(type="text", text="I've prepared a booking — tap Confirm.", citations=None)]),
        ], "Book me with the knee doctor")
        body = r.json()
        self.assertEqual(len(body["proposals"]), 1)
        action_id = body["proposals"][0]["id"]
        before = client.get(f"/patients/{self.sara['id']}/appointments", headers=self.sara_h)
        self.assertFalse(any("2099-01-05" in str(a) for a in before.json()))  # not booked yet

        # a carer can't approve it; the patient can, once
        self.assertEqual(client.post(f"/agent/actions/{action_id}/confirm", headers=self.care_h).status_code, 403)
        ok = client.post(f"/agent/actions/{action_id}/confirm", headers=self.sara_h)
        self.assertEqual(ok.json()["status"], "done", ok.text)
        self.assertEqual(client.post(f"/agent/actions/{action_id}/confirm", headers=self.sara_h).status_code, 409)
        after = client.get(f"/patients/{self.sara['id']}/appointments", headers=self.sara_h)
        self.assertTrue(any("2099-01-05" in str(a) for a in after.json()))

    def test_decline_does_nothing(self):
        r, _ = self.run_agent([
            NS(stop_reason="tool_use", content=[tool_use("t1", "propose_carer_alert", {"message": "Pain is worse today"})]),
            final([NS(type="text", text="Ready when you are.", citations=None)]),
        ])
        aid = r.json()["proposals"][0]["id"]
        self.assertEqual(client.post(f"/agent/actions/{aid}/decline", headers=self.sara_h).json()["status"], "declined")
        pending = client.get(f"/agent/actions/{self.sara['id']}", headers=self.sara_h).json()
        self.assertNotIn(aid, [a["id"] for a in pending])

    def test_past_time_is_rejected_as_tool_error(self):
        r, fake = self.run_agent([
            NS(stop_reason="tool_use", content=[tool_use("t1", "propose_appointment", {
                "department": "GP", "datetime": "2001-01-01T09:00", "reason": "x"})]),
            final([NS(type="text", text="Which day suits you?", citations=None)]),
        ])
        self.assertEqual(r.json()["proposals"], [])
        self.assertTrue(fake.requests[1]["messages"][-1]["content"][0]["is_error"])

    def test_emergency_alerts_immediately(self):
        r, _ = self.run_agent([
            NS(stop_reason="tool_use", content=[tool_use("t1", "emergency_alert", {"reason": "Chest pain"})]),
            final([NS(type="text", text="Call 998 now.", citations=None)]),
        ], "I have crushing chest pain")
        body = r.json()
        self.assertTrue(body["emergency"])
        self.assertIn("emergency", [s["kind"] for s in body["steps"]])

    def test_agent_only_touches_the_signed_in_patient(self):
        ai._claude = FakeClaude([])
        r = client.post("/agent/run", headers=self.sara_h, json={"patient_id": self.other_id, "message": "hi"})
        self.assertEqual(r.status_code, 403)
        r = client.post("/agent/run", headers=self.care_h, json={"patient_id": self.sara["id"], "message": "hi"})
        self.assertEqual(r.status_code, 403)

    def test_loop_is_capped(self):
        from backend.agents.care_agent import MAX_TURNS
        turns = [NS(stop_reason="tool_use", content=[tool_use(f"t{i}", "get_symptoms", {})]) for i in range(MAX_TURNS)]
        r, fake = self.run_agent(turns)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(fake.requests), MAX_TURNS)

    def test_offline_returns_503_for_fallback(self):
        ai._claude = None
        r = client.post("/agent/run", headers=self.sara_h, json={"patient_id": self.sara["id"], "message": "hi"})
        self.assertEqual(r.status_code, 503)


if __name__ == "__main__":
    unittest.main()
