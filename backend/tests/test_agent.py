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
from backend.ai.gemini_client import gemini  # noqa: E402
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


def _check_like_api(messages):
    """The same tool_result rules the real API enforces (400s found by the live evals)."""
    for m in messages:
        if m["role"] != "user" or isinstance(m["content"], str):
            continue
        for block in m["content"]:
            c = block.get("content")
            if isinstance(c, list):
                assert all(isinstance(b, dict) and "type" in b for b in c), "tool_result blocks need a type"
                kinds = {b["type"] for b in c}
                assert "search_result" not in kinds or kinds == {"search_result"}, "search_result can't mix with other blocks"


class FakeClaude:
    """Plays back scripted turns and records every request."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.requests = []
        self.beta = NS(messages=NS(create=self._create))

    async def _create(self, **kw):
        _check_like_api(kw["messages"])
        self.requests.append({**kw, "messages": list(kw["messages"])})  # snapshot
        return self.turns.pop(0)


def final(text_blocks):
    return NS(stop_reason="end_turn", content=text_blocks)


class KnowledgeTests(unittest.TestCase):
    def test_finds_the_right_source(self):
        self.assertEqual(knowledge.search("I fell and can't get up")[0].id, "nhs-falls")
        top2 = {e.id for e in knowledge.search("ibuprofen with warfarin")[:2]}
        self.assertEqual(top2, {"nhs-ibuprofen", "nhs-warfarin"})
        self.assertEqual(knowledge.search("how do I use my asthma inhaler")[0].id, "nhs-asthma")
        self.assertEqual(knowledge.search("my lips are swelling, allergic reaction")[0].id, "nhs-allergies")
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


class LibraryGrowthTests(unittest.TestCase):
    def test_new_topics_found(self):
        cases = {"I feel confused and have a urine infection": "nhs-uti", "my calf is swollen after surgery": "nhs-dvt",
                 "it is very hot and I feel dizzy and sweaty": "nhs-heat", "warfarin and grapefruit": "nhs-warfarin",
                 "I keep forgetting things, is it dementia": "nhs-dementia", "I feel lonely at home": "nhs-loneliness"}
        for q, want in cases.items():
            self.assertIn(want, [e.id for e in knowledge.search(q)], q)

    def test_videos_are_from_official_channels(self):
        # every channel was checked with YouTube oEmbed (author_name) before adding
        official = {
            'Age UK',
            'American Heart Association',
            'Anaphylaxis UK',
            'Asthma + Lung UK',
            "Alzheimer's Society",
            'Better Health (NHS)',
            'British Heart Foundation',
            'British Pharmacological Society',
            'British Red Cross',
            'Chartered Society of Physiotherapy',
            'Chesterfield Royal Hospital (NHS)',
            'Cleveland Clinic',
            'Dartmouth Health',
            'Diabetes UK',
            'Every Mind Matters (NHS)',
            "Leicester's Hospitals (NHS)",
            'Lung Health Foundation',
            'Mayo Clinic',
            'Mayo Clinic Health System',
            'Moorfields Eye Hospital',
            'NHS',
            'NHS 24',
            'NHS Adult Hearing Services',
            'NHS Ayrshire & Arran',
            'NHS England',
            'NHS Essex',
            'NHS Fife',
            'NHS Greater Glasgow and Clyde',
            'NHS North East London',
            'NHS Tayside',
            'RNIB',
            'Royal Osteoporosis Society',
            'Shropshire Community Health NHS Trust',
            'Singapore General Hospital',
            'Southport and Ormskirk Hospital NHS Trust',
            'Thrombosis UK',
            'University of West London',
            'West Midlands Ambulance Service (NHS)',
            'Worcestershire Acute Hospitals NHS Trust',
            'World Health Organization',
        }
        _, entries = knowledge.library()
        vids = [v for e in entries for v in e.videos]
        self.assertGreaterEqual(len({v["id"] for v in vids}), 75)
        # every topic has at least one video
        self.assertTrue(all(e.videos for e in entries))
        for v in vids:
            self.assertIn(v["channel"], official)
            self.assertRegex(v["id"], r"^[A-Za-z0-9_-]{11}$")

    def test_videos_follow_citations(self):
        vids = knowledge.videos_for(["https://www.nhs.uk/conditions/stroke/symptoms/"])
        self.assertTrue(vids and all(v["channel"] == "NHS" for v in vids))
        self.assertEqual(knowledge.videos_for([]), [])

    def test_medicine_lookup(self):
        self.assertEqual(knowledge.for_medicine("Warfarin 3mg").id, "nhs-warfarin")
        self.assertEqual(knowledge.for_medicine("Ibuprofen 400mg").id, "nhs-ibuprofen")
        self.assertIsNone(knowledge.for_medicine("Lisinopril"))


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
        self._real_gemini = gemini._client
        gemini._client = None  # tests never call the real Gemini
        ai._claude_paused_until = 0.0

    def tearDown(self):
        ai._claude = self._real
        gemini._client = self._real_gemini
        ai._claude_paused_until = 0.0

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

    def stream(self, path, body):
        import json as _json
        with client.stream("POST", path, headers=self.sara_h, json=body) as r:
            self.assertEqual(r.status_code, 200)
            self.assertIn("ndjson", r.headers["content-type"])
            return [_json.loads(line) for line in r.iter_lines() if line]

    def test_steps_stream_live_in_order(self):
        ai._claude = FakeClaude([
            NS(stop_reason="tool_use", content=[
                tool_use("t1", "get_medicines", {}),
                tool_use("t2", "search_medical_guidance", {"query": "ibuprofen"}),
            ]),
            final([NS(type="text", text="Take it with food.", citations=None)]),
        ])
        events = self.stream("/agent/run/stream", {"patient_id": self.sara["id"], "message": "Can I take ibuprofen?"})
        kinds = [(e["type"], e.get("state")) for e in events]
        self.assertEqual(kinds, [
            ("thinking", None), ("tool", "running"), ("tool", "done"), ("tool", "running"), ("tool", "done"),
            ("thinking", None), ("result", None),
        ])
        self.assertEqual(events[1]["text"], "Checking your medicines")
        self.assertIn("ibuprofen", events[3]["text"])
        self.assertEqual(events[-1]["result"]["steps"][1]["tool"], "search_medical_guidance")
        # A library lookup alone does not constitute a citation in the final answer.
        self.assertIn("could not verify", events[-1]["result"]["reply"])
        self.assertNotIn("Take it with food.", events[-1]["result"]["reply"])

    def test_stream_reports_offline_as_error_event(self):
        ai._claude = None
        events = self.stream("/agent/run/stream", {"patient_id": self.sara["id"], "message": "hi"})
        self.assertEqual(events[-1]["type"], "error")
        self.assertEqual(events[-1]["status"], 503)

    def test_stream_is_checked_like_run(self):
        r = client.post("/agent/run/stream", headers=self.sara_h, json={"patient_id": self.other_id, "message": "hi"})
        self.assertEqual(r.status_code, 403)
        r = client.post("/agent/run/stream", headers=self.care_h, json={"patient_id": self.sara["id"], "message": "hi"})
        self.assertEqual(r.status_code, 403)

    def test_review_streams_and_works_offline(self):
        ai._claude = None
        events = self.stream("/agent/review/stream", {"patient_id": self.sara["id"]})
        self.assertEqual(events[-1]["type"], "result")
        self.assertEqual(events[-1]["result"]["agent"], "rules-only")
        self.assertTrue(events[-1]["result"]["signals"])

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

    def test_list_results_are_sent_as_text(self):
        _, fake = self.run_agent([
            NS(stop_reason="tool_use", content=[tool_use("t1", "get_appointments", {}), tool_use("t2", "get_labs", {})]),
            final([NS(type="text", text="ok", citations=None)]),
        ])
        for block in fake.requests[1]["messages"][-1]["content"]:
            self.assertIsInstance(block["content"], str)

    def test_record_citations_are_not_listed_as_sources(self):
        cite = NS(type="search_result_location", source="sanadi:patient-record", title="Your medicine list", cited_text="x")
        r, _ = self.run_agent([final([NS(type="text", text="You take ibuprofen.", citations=[cite])])])
        self.assertEqual(r.json()["sources"], [])

    def test_loop_is_capped(self):
        from backend.agents.care_agent import MAX_TURNS
        turns = [NS(stop_reason="tool_use", content=[tool_use(f"t{i}", "get_symptoms", {})]) for i in range(MAX_TURNS)]
        r, fake = self.run_agent(turns)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(fake.requests), MAX_TURNS)

    def test_cited_answer_brings_official_video(self):
        cite = NS(type="search_result_location", source="https://www.nhs.uk/conditions/stroke/symptoms/",
                  title="Stroke", cited_text="FAST signs of a stroke")
        r, _ = self.run_agent([final([NS(type="text", text="Act FAST.", citations=[cite])])], "What are stroke signs?")
        vids = r.json()["videos"]
        self.assertTrue(vids)
        self.assertEqual(vids[0]["channel"], "NHS")

    def test_medicine_safety_check_returns_cited_pages(self):
        r, fake = self.run_agent([
            NS(stop_reason="tool_use", content=[tool_use("t1", "check_medicine_safety", {})]),
            final([NS(type="text", text="Here is what to watch.", citations=None)]),
        ], "Is it safe to add a painkiller?")
        content = fake.requests[1]["messages"][-1]["content"][0]["content"]
        self.assertTrue(all(b["type"] == "search_result" for b in content))
        self.assertEqual(content[0]["source"], "sanadi:patient-record")
        self.assertEqual(r.json()["steps"][0]["tool"], "check_medicine_safety")

    def test_memory_saved_used_and_deletable(self):
        self.run_agent([
            NS(stop_reason="tool_use", content=[tool_use("t1", "remember_about_patient", {"fact": "Prefers morning appointments"})]),
            final([NS(type="text", text="Noted.", citations=None)]),
        ], "I like mornings best")
        mems = client.get(f"/agent/memory/{self.sara['id']}", headers=self.sara_h).json()
        mem = next(m for m in mems if m["fact"] == "Prefers morning appointments")
        # the next run sees it in context
        _, fake = self.run_agent([final([NS(type="text", text="Hi", citations=None)])])
        self.assertIn("Prefers morning appointments", fake.requests[0]["messages"][0]["content"])
        # carer can't delete; patient can
        self.assertEqual(client.delete(f"/agent/memory/{mem['id']}", headers=self.care_h).status_code, 403)
        self.assertEqual(client.delete(f"/agent/memory/{mem['id']}", headers=self.sara_h).status_code, 200)

    def test_weekly_review_works_offline_and_online(self):
        ai._claude = None
        r = client.post("/agent/review", headers=self.sara_h, json={"patient_id": self.sara["id"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["agent"], "rules-only")
        self.assertTrue(r.json()["signals"])
        fake = FakeClaude([final([NS(type="text", text="Your week looks steady.", citations=None)])])
        ai._claude = fake
        r = client.post("/agent/review", headers=self.sara_h, json={"patient_id": self.sara["id"]})
        self.assertEqual(r.json()["agent"], "claude-care-agent")
        self.assertIn("PROACTIVE CARE REVIEW", fake.requests[0]["messages"][0]["content"])
        self.assertEqual(client.post("/agent/review", headers=self.care_h, json={"patient_id": self.sara["id"]}).status_code, 403)

    def test_gemini_takes_over_when_claude_is_out_of_credit(self):
        import anthropic
        import httpx

        class Broke:
            def __init__(self):
                self.beta = NS(messages=NS(create=self._create))
                self.calls = 0

            async def _create(self, **kw):
                self.calls += 1
                req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
                raise anthropic.BadRequestError(
                    "Your credit balance is too low to access the Anthropic API.",
                    response=httpx.Response(400, request=req), body=None)

        class FakeGemini:
            def __init__(self, turns):
                self.turns = list(turns)
                self.aio = NS(models=NS(generate_content=self._gen))

            async def _gen(self, **kw):
                return self.turns.pop(0)

        def g(parts):
            return NS(candidates=[NS(content=NS(role="model", parts=parts))])

        broke = Broke()
        ai._claude = broke
        gemini._client = FakeGemini([
            g([NS(text=None, function_call=NS(name="search_medical_guidance", args={"query": "stroke signs"}))]),
            g([NS(text="## In short\nCall 998 now if a face droops. [S1]", function_call=None)]),
        ])
        r = client.post("/agent/run", headers=self.sara_h, json={"patient_id": self.sara["id"], "message": "stroke signs?"})
        body = r.json()
        self.assertEqual(body["agent"], "gemini-care-agent", r.text)
        self.assertIn("[1]", body["reply"])
        self.assertNotIn("[S1]", body["reply"])
        self.assertTrue(body["sources"][0]["url"].startswith("https://www.nhs.uk/"))
        self.assertTrue(body["videos"])
        # Claude is now paused: the next message goes straight to Gemini
        gemini._client = FakeGemini([g([NS(text="Hello", function_call=None)])])
        client.post("/agent/run", headers=self.sara_h, json={"patient_id": self.sara["id"], "message": "hi"})
        self.assertEqual(broke.calls, 1)

    def test_gemini_citation_markers_are_forgiving(self):
        from backend.agents.care_agent import _gemini_citations
        labels = {"https://a": 1, "https://b": 2}
        titles = {"https://a": "A", "https://b": "B"}
        quotes = {"https://a": ["qa"], "https://b": ["qb"]}
        reply, src = _gemini_citations("Less salt [2]. Walk [S1].", labels, titles, quotes)
        self.assertEqual(reply, "Less salt [1]. Walk [2].")
        self.assertEqual([s["title"] for s in src], ["B", "A"])
        reply, src = _gemini_citations("Made up [9] source.", labels, titles, quotes)
        self.assertEqual(reply, "Made up source.")
        self.assertEqual(len(src), 2)  # still shows what it read

    def test_offline_returns_503_for_fallback(self):
        ai._claude = None
        r = client.post("/agent/run", headers=self.sara_h, json={"patient_id": self.sara["id"], "message": "hi"})
        self.assertEqual(r.status_code, 503)


if __name__ == "__main__":
    unittest.main()
