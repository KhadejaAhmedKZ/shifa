"""Sanadi Care Agent — Claude with tools, a cited reference library, and
patient approval before anything changes.

The loop (Claude API, manual tool-use loop):
  1. Claude reads the patient's real record through read-only tools
     (medicines, visits, check-in trend, symptoms, labs, rehab, risk).
  2. For any health fact it searches the built-in medical library; results
     come back as ``search_result`` blocks, so the reply cites its sources.
  3. Anything that would change the record (booking, alerting the carer,
     asking the doctor to review, logging a symptom) is only *proposed*: it
     is saved as a pending ``AgentAction`` the patient confirms in the app.
  4. A possible emergency alerts the care circle at once — no waiting.

Every tool is bound to the patient id the server authorised; the model never
chooses whose record it reads.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta

import anthropic
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.ai import knowledge, memory
from backend.ai.gemini_client import gemini
from backend.ai.llm import ai
from backend.models import AgentAction, AgentMemory, LabResult, User
from backend.services import (
    appointment_service,
    checkin_service,
    medication_service,
    notification_service,
    patient_service,
    rehab_service,
    risk_service,
)
from backend.utils.language import instruction as lang_instruction

logger = logging.getLogger("sanadi.care_agent")

MAX_TURNS = 8
RECORD_SOURCE = "sanadi:patient-record"  # citations to the patient's own record, not shown as sources  # tool rounds per message; a normal answer needs 2-4

SYSTEM = """You are Sanadi, the care coordinator in a healthy-ageing app used in the UAE by older adults, their family carers and their doctors. You are talking with the patient.

How you work:
- Look things up before you answer. When the question touches the patient's own health, medicines, visits, check-ins or progress, call the record tools first and base the answer on what they return.
- Health facts must come from the reference library. Before stating any medical fact, threshold, dose or safety advice, call search_medical_guidance and rely on the passages it returns; they are cited automatically. Feelings are health too: loneliness, grief, low mood, worry, stress and poor sleep need a library search just like a medicine question, even when the message sounds like a chat. If the library has nothing relevant, say plainly that you don't have a vetted source for that and suggest asking their doctor or pharmacist. You may still be warm and practical without a source, but do not present unsourced medical claims.
- You support, you don't diagnose. Never tell someone they have a condition and never change or stop a medicine dose; suggest discussing it with their doctor or pharmacist.
- Changes need the patient's approval. To book a visit, alert the family carer, ask the doctor to review, or log a symptom, use the matching propose_ tool. It does not happen yet: tell the patient it is waiting for them to tap Confirm, and never say it is done.
- Emergencies come first. If something sounds like a possible emergency (chest pain, stroke signs, a fall with a head or hip injury or not being able to get up, severe breathing difficulty, fainting, very low blood sugar with confusion), call emergency_alert straight away, then tell them to call 998 for an ambulance in the UAE (or 999), and give the key safety steps from the library.
- Medicines: when the patient asks about a medicine, a new symptom that could be a side effect, or adding something (a painkiller, a supplement, grapefruit), call check_medicine_safety and explain any warnings from the library in plain words.
- Memory: when the patient tells you something lasting that will help future care (who they live with, a preference like morning visits, a goal, something they find hard), save it with remember_about_patient. Never save passwords, ID numbers or other sensitive numbers. Use what you remember naturally.
- The library uses UK sources: where they mention 999 or NHS 111, use 998 (ambulance) or the patient's doctor or care team instead.

How to write the answer (very important):
The reader may be 80, may not have finished school, and has no medical knowledge. Write so a 10-year-old would understand.
- Short sentences, about 12 words or fewer. Everyday words only.
- Say what the sources mean in your own simple words. Never copy long sentences from them.
- If you must use a medical word, explain it right away in brackets, e.g. "AF (your heart beats in an uneven way)".
- Talk to them as "you". Be kind, calm and never scary. Use their first name once.
- No tables, no long lists, no percentages unless they really help.
- Always use exactly this layout, with these headings in this order, and leave out a section only if it truly has nothing:
## In short
One or two sentences that answer the question.
## What you can do
2 to 4 short steps, each starting with "- " and an action word (Take, Drink, Rest, Call...).
## Get help straight away if
1 to 3 short warning signs, each starting with "- ", ending with who to call (998 for an ambulance in the UAE, or your doctor).
## Good to know
One or two short sentences, optional.
Keep the four "## " headings exactly in English as written above, even when you reply in Arabic or Urdu; write everything under them in the reply language.
If you prepared something for their approval, say so in "What you can do" (e.g. "- Tap Confirm below to book the visit")."""


def _tool(name: str, description: str, properties: dict | None = None) -> dict:
    props = properties or {}
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": props,
            "required": list(props),
            "additionalProperties": False,
        },
    }


TOOLS = [
    _tool("get_medicines", "The patient's active medicines with dose and schedule, adherence over recent doses, and doses missed recently."),
    _tool("get_appointments", "The patient's upcoming visits (department, date and time, reason)."),
    _tool("get_checkin_trend", "Camera check-in results (heart rate, breathing rate, HRV, posture) compared with the patient's own usual baseline, plus any drift alerts. These are wellness estimates, not diagnoses."),
    _tool("get_symptoms", "The patient's recently logged symptoms and pain scores (0-10)."),
    _tool("get_labs", "The patient's recent lab results with reference ranges and flags."),
    _tool("get_rehab_progress", "Exercise and rehab sessions: totals, level, average pain and form accuracy, recent sessions."),
    _tool("get_risk_summary", "The care team's risk score for the patient (0-100) and the reasons behind it."),
    _tool(
        "search_medical_guidance",
        "Search Sanadi's vetted medical reference library (WHO, NHS, American Heart Association) and return the most relevant passages with their sources. Use it before stating any health fact. Search in English with a few key words.",
        {"query": {"type": "string", "description": "A few key words, e.g. 'ibuprofen blood thinner' or 'fall can't get up'."}},
    ),
    _tool(
        "check_medicine_safety",
        "Look up each of the patient's active medicines in the reference library (dosing, interactions, foods to avoid, warning signs). Returns cited passages; medicines without a library page are listed so you can say there is no vetted source.",
    ),
    _tool(
        "remember_about_patient",
        "Save one short, lasting fact the patient shared (e.g. 'Lives alone; son Omar visits on weekends', 'Prefers morning appointments'). Saved straight away; the patient can see and delete it.",
        {"fact": {"type": "string", "description": "One short sentence, in English."}},
    ),
    _tool(
        "propose_appointment",
        "Propose booking a visit. It is saved for the patient to confirm in the app; it is not booked yet.",
        {
            "department": {"type": "string", "description": "e.g. Orthopaedics, Cardiology, Endocrinology, General Practice."},
            "datetime": {"type": "string", "description": "Local date and time in ISO format, e.g. 2026-12-14T10:30."},
            "reason": {"type": "string", "description": "Short reason in plain words."},
        },
    ),
    _tool(
        "propose_carer_alert",
        "Propose sending a message to the patient's family carer. Saved for the patient to confirm first.",
        {"message": {"type": "string", "description": "What the carer should know, in one or two sentences."}},
    ),
    _tool(
        "propose_doctor_review",
        "Propose asking the care team's doctor to review the patient soon. Saved for the patient to confirm first.",
        {"reason": {"type": "string", "description": "Why a review is needed, in one or two sentences."}},
    ),
    _tool(
        "propose_symptom_log",
        "Propose saving a symptom to the patient's record so their doctor sees it. Saved for the patient to confirm first.",
        {
            "description": {"type": "string", "description": "The symptom in the patient's words."},
            "pain_level": {"type": "integer", "description": "Pain 0-10 if the patient gave one, or -1 if not."},
        },
    ),
    _tool(
        "emergency_alert",
        "Use only for a possible emergency. Immediately alerts the patient's family carer. Then tell the patient to call 998.",
        {"reason": {"type": "string", "description": "What happened, briefly."}},
    ),
]

READ_LABELS = {
    "get_medicines": ("💊", "Checked your medicines"),
    "get_appointments": ("📅", "Checked your upcoming visits"),
    "get_checkin_trend": ("📷", "Compared your check-ins with your usual"),
    "get_symptoms": ("📝", "Read your recent symptoms"),
    "get_labs": ("🧪", "Looked at your lab results"),
    "get_rehab_progress": ("🏃", "Reviewed your exercise progress"),
    "get_risk_summary": ("🩺", "Reviewed your care team's risk notes"),
    "check_medicine_safety": ("💊", "Checked your medicines against NHS guidance"),
}
# Shown while a tool is still running (the finished step uses READ_LABELS / _step).
RUNNING_LABELS = {
    "get_medicines": "Checking your medicines",
    "get_appointments": "Checking your upcoming visits",
    "get_checkin_trend": "Comparing your check-ins with your usual",
    "get_symptoms": "Reading your recent symptoms",
    "get_labs": "Looking at your lab results",
    "get_rehab_progress": "Reviewing your exercise progress",
    "get_risk_summary": "Reviewing your care team's notes",
    "check_medicine_safety": "Checking your medicines against NHS guidance",
    "search_medical_guidance": "Searching trusted health guidance",
    "remember_about_patient": "Saving this for next time",
    "emergency_alert": "Alerting your care circle",
}
PROPOSE_KINDS = {
    "propose_appointment": "appointment",
    "propose_carer_alert": "carer_alert",
    "propose_doctor_review": "doctor_review",
    "propose_symptom_log": "symptom_log",
}


class CareAgent:
    def __init__(self, db: Session, patient: User):
        self.db = db
        self.patient = patient
        self.steps: list[dict] = []
        self.proposals: list[dict] = []
        self.emergency = False
        self._review = False
        self.on_event = None  # optional callback(dict): live progress for streaming UIs

    def _emit(self, event: dict) -> None:
        if self.on_event:
            try:
                self.on_event(event)
            except Exception:  # a broken listener must not break the answer
                logger.exception("Progress listener failed")

    def _thinking(self, first: bool, review: bool = False) -> None:
        if first:
            text = "Looking over your week" if review else "Reading your question"
        else:
            text = "Reading what I found"
        self._emit({"type": "thinking", "text": text})

    # ------------------------------------------------------------ tools
    def _run_tool(self, name: str, args: dict):
        """Returns tool_result content (str or list of blocks) and a short step detail."""
        pid = self.patient.id
        db = self.db
        if name == "get_medicines":
            meds = medication_service.list_medications(db, pid)
            missed = medication_service.missed_doses(db, pid)
            adherence = medication_service.adherence_rate(db, pid)
            data = {
                "medicines": [{"name": m.name, "dosage": m.dosage, "schedule": m.schedule} for m in meds],
                "adherence_percent": round(adherence * 100),
                "recent_missed_doses": [
                    {"medicine": l.medication.name if l.medication else "", "scheduled_for": l.scheduled_for.isoformat(timespec="minutes")}
                    for l in missed[:10]
                ],
            }
            return data, f"{len(meds)} medicine(s) · adherence {data['adherence_percent']}% · {len(missed)} missed"
        if name == "get_appointments":
            appts = appointment_service.list_appointments(db, pid, upcoming_only=True)
            data = [{"department": a.department, "when": a.scheduled_for.isoformat(timespec="minutes"), "reason": a.reason, "video": a.is_video} for a in appts[:10]]
            return data, f"{len(data)} upcoming visit(s)" if data else "No upcoming visits"
        if name == "get_checkin_trend":
            rows = list(reversed(checkin_service.list_checkins(db, pid, limit=30)))
            if not rows:
                return {"checkins": 0, "note": "No camera check-ins yet."}, "No check-ins yet"
            analysis = checkin_service.analyse(rows)
            latest = checkin_service.serialize(rows[-1])
            data = {"checkins": len(rows), "latest": latest, "metrics": analysis.get("metrics"), "alerts": [a.get("message_en") or a for a in analysis.get("alerts", [])]}
            return data, f"{len(rows)} check-in(s) · {len(data['alerts'])} drift alert(s)"
        if name == "get_symptoms":
            rows = patient_service.recent_symptoms(db, pid, limit=10)
            data = [{"when": s.logged_at.isoformat(timespec="minutes"), "description": s.description, "pain": s.pain_level} for s in rows]
            return data, f"{len(data)} recent symptom note(s)"
        if name == "get_labs":
            rows = db.scalars(select(LabResult).where(LabResult.patient_id == pid).order_by(LabResult.taken_at.desc()).limit(15)).all()
            data = [{"test": r.test_name, "value": r.value, "unit": r.unit, "range": r.reference_range, "status": r.status, "date": r.taken_at.date().isoformat()} for r in rows]
            flagged = sum(1 for r in rows if r.status != "normal")
            return data, f"{len(data)} result(s) · {flagged} outside range" if data else "No lab results"
        if name == "get_rehab_progress":
            data = rehab_service.progress(db, pid)
            return data, f"{data['total_sessions']} session(s) · level {data['level']}"
        if name == "get_risk_summary":
            data = risk_service.compute_risk(db, pid)
            return data, f"risk {data.get('score')}/100 · {data.get('level')}"
        if name == "search_medical_guidance":
            hits = knowledge.search(str(args.get("query", "")), k=3)
            if not hits:
                return "No matching guidance in the library.", f"“{args.get('query', '')}” — no vetted source found"
            return knowledge.as_search_results(hits), "Found: " + "; ".join(h.org for h in hits)
        if name == "check_medicine_safety":
            meds = medication_service.list_medications(db, pid)
            found, missing = [], []
            for m in meds:
                e = knowledge.for_medicine(m.name)
                (found if e else missing).append((m, e))
            entries = list({e.id: e for _, e in found}.values())
            summary = "Patient's medicines: " + (", ".join(f"{m.name} {m.dosage}".strip() for m in meds) or "none recorded")
            if missing:
                summary += ". No library page for: " + ", ".join(m.name for m, _ in missing) + " (say there is no vetted source; suggest the pharmacist)."
            # A tool result with search_result blocks may contain nothing else, so the
            # medicine list travels as its own (record) search result.
            record = {"type": "search_result", "source": RECORD_SOURCE, "title": "Your medicine list (Sanadi record)",
                      "content": [{"type": "text", "text": summary}], "citations": {"enabled": True}}
            return [record] + knowledge.as_search_results(entries), f"{len(entries)} of {len(meds)} medicine(s) found in the library"
        if name == "remember_about_patient":
            fact = " ".join(str(args.get("fact", "")).split())[:300]
            if not fact:
                return "Error: empty fact.", "Nothing to remember"
            known = {r.fact.lower() for r in db.scalars(select(AgentMemory).where(AgentMemory.patient_id == pid)).all()}
            if fact.lower() not in known:
                db.add(AgentMemory(patient_id=pid, fact=fact))
                db.commit()
            return "Saved. The patient can see and delete it under 'What Sanadi remembers'.", fact
        if name in PROPOSE_KINDS:
            return self._propose(PROPOSE_KINDS[name], args)
        if name == "emergency_alert":
            self.emergency = True
            reason = str(args.get("reason", ""))[:300]
            sent = notification_service.notify_caregivers(
                db, patient_id=pid, title="🚨 Urgent: possible emergency",
                body=f"{self.patient.name}: {reason}", scope="safety",
            )
            return {"carers_alerted": len(sent)}, f"Alerted {len(sent)} family carer(s) now"
        return f"Unknown tool {name}", "Unknown tool"

    def _propose(self, kind: str, args: dict):
        if kind == "appointment":
            when = _parse_dt(args.get("datetime", ""))
            if not when:
                return "Error: datetime must be ISO like 2026-12-14T10:30. Ask the patient for a date and time.", "Needs a date and time"
            if when < datetime.utcnow():
                return "Error: that time is in the past. Ask the patient for a future date and time.", "Time is in the past"
            payload = {"department": str(args.get("department") or "General")[:120], "datetime": when.isoformat(timespec="minutes"), "reason": str(args.get("reason", ""))[:300]}
            summary = f"Book {payload['department']} on {when:%a %d %b, %H:%M}"
        elif kind == "carer_alert":
            payload = {"message": str(args.get("message", ""))[:400]}
            summary = "Send your family carer a message"
        elif kind == "doctor_review":
            payload = {"reason": str(args.get("reason", ""))[:400]}
            summary = "Ask your doctor to review you soon"
        else:
            payload = {"description": str(args.get("description", ""))[:500], "pain_level": None if args.get("pain_level") in (None, -1) else patient_service.clamp_pain(args.get("pain_level"))}
            summary = "Save this symptom to your record"
        why = next(iter(payload.values()), "") if kind != "appointment" else payload["reason"]
        action = AgentAction(patient_id=self.patient.id, kind=kind, payload=json.dumps(payload), summary=summary, why=str(why)[:400])
        self.db.add(action)
        self.db.commit()
        self.db.refresh(action)
        self.proposals.append(serialize_action(action))
        return (
            f"Saved as proposal #{action.id}. It has NOT happened yet: the patient must tap Confirm in the app.",
            summary + " — waiting for your OK",
        )

    # ------------------------------------------------------------ loop
    async def run(self, message: str, review: dict | None = None) -> dict | None:
        """One patient message through the agent: Claude first, Gemini if Claude is
        unavailable (no key, out of credit, outage). None means no AI is available.
        With ``review`` (from care_signals) the agent runs a proactive care review."""
        self._review = bool(review)
        context = self._context(message, review)
        if ai.claude_online:
            result = await self._run_claude(context, message)
            if result is not None:
                return result
        if gemini.online:
            try:
                return await self._run_gemini(context, message)
            except Exception:  # never crash the chat; the page falls back further
                logger.exception("Gemini care agent failed")
                return self._finish("", [], message, engine="gemini") if self.steps else None
        return None

    def _context(self, message: str, review: dict | None) -> str:
        history = memory.format_history(memory.load_history(self.db, self.patient.id))
        remembered = self.db.scalars(
            select(AgentMemory).where(AgentMemory.patient_id == self.patient.id).order_by(AgentMemory.created_at).limit(30)
        ).all()
        notes = "\n".join(f"- {r.fact}" for r in remembered) or "(nothing yet)"
        first_name = (self.patient.name or "").split(" ")[0]
        return (
            f"Patient: {first_name} ({patient_service.patient_summary(self.patient)})\n"
            f"Today (UTC): {datetime.utcnow():%A %d %B %Y, %H:%M}\n"
            f"What you remember about them:\n{notes}\n\n"
            f"Earlier conversation:\n{history}\n\n"
            + (
                "PROACTIVE CARE REVIEW. The patient tapped 'Review my week'. The app found these signals "
                f"in their record:\n{json.dumps(review['signals'], indent=1)}\n"
                "Check the record tools for the signals that matter, explain simply what looks good and what "
                "needs attention (with cited guidance), and propose at most 2 helpful next steps. "
                "If nothing needs attention, say so warmly and suggest one small healthy habit."
                if review else f"Patient's message: {message}"
            )
        )

    def _call_tool(self, name: str, args: dict):
        """Run one tool safely and record the step. Returns (content, is_error)."""
        running = RUNNING_LABELS.get(name) or ("Preparing a step for your approval" if name in PROPOSE_KINDS else name)
        if name == "search_medical_guidance" and args.get("query"):
            running += f": “{args['query']}”"
        self._emit({"type": "tool", "state": "running", "i": len(self.steps), "text": running,
                    "icon": _step(name, args, "")["icon"]})
        try:
            content, detail = self._run_tool(name, args)
            is_error = isinstance(content, str) and content.startswith("Error:")
        except Exception as exc:  # a broken tool must not break the chat
            logger.exception("Tool %s failed", name)
            content, detail, is_error = f"Error: {exc.__class__.__name__}", "Couldn't read this part", True
        step = _step(name, args, detail)
        self.steps.append(step)
        self._emit({"type": "tool", "state": "done", "i": len(self.steps) - 1, "step": step})
        return content, is_error

    # ------------------------------------------------------------ Claude
    async def _run_claude(self, context: str, message: str) -> dict | None:
        client = ai._claude
        messages: list = [{"role": "user", "content": context}]
        response = None
        steps_before = len(self.steps)  # e.g. the offline safety screen
        for turn in range(MAX_TURNS):
            self._thinking(turn == 0, self._review)
            try:
                response = await client.beta.messages.create(
                    model=ai.claude_model,
                    max_tokens=16000,
                    system=SYSTEM + lang_instruction(),
                    tools=TOOLS,
                    messages=messages,
                    output_config={"effort": "medium"},
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                )
            except (anthropic.APIStatusError, anthropic.APIConnectionError) as exc:
                logger.warning("Care agent call failed: %s", exc)
                ai.note_claude_error(exc)
                if response is None and len(self.steps) == steps_before:
                    return None  # nothing happened yet: let Gemini answer from scratch
                return self._finish("", [], message)

            if response.stop_reason == "refusal":
                return self._finish("", [], message)
            # Keep the assistant turn exactly as returned (thinking blocks included).
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason != "tool_use":
                break

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                content, is_error = self._call_tool(block.name, dict(block.input or {}))
                is_blocks = isinstance(content, list) and content and all(isinstance(b, dict) and "type" in b for b in content)
                if not isinstance(content, str) and not is_blocks:
                    content = json.dumps(content, default=str)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": content, **({"is_error": True} if is_error else {})})
            messages.append({"role": "user", "content": results})
        reply, sources = _reply_with_citations(response)
        return self._finish(reply, sources, message)

    # ------------------------------------------------------------ Gemini (takeover)
    async def _run_gemini(self, context: str, message: str) -> dict:
        from google.genai import types

        labels: dict[str, int] = {}  # source url -> S number
        passages: dict[str, list[str]] = {}
        titles: dict[str, str] = {}

        def as_text(content) -> str:
            if isinstance(content, str):
                return content
            if isinstance(content, list) and content and all(isinstance(b, dict) and b.get("type") == "search_result" for b in content):
                parts = []
                for b in content:
                    body = " ".join(c["text"] for c in b["content"])
                    if not str(b["source"]).startswith("http"):
                        parts.append(f"{b['title']}: {body}")
                        continue
                    n = labels.setdefault(b["source"], len(labels) + 1)
                    passages[b["source"]] = [c["text"] for c in b["content"]]
                    titles[b["source"]] = b["title"]
                    parts.append(f"[S{n}] {b['title']}\n{body}")
                return "\n\n".join(parts)
            return json.dumps(content, default=str)

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM + GEMINI_CITING + lang_instruction(),
            tools=[types.Tool(function_declarations=[_gemini_decl(t) for t in TOOLS])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.3,
        )
        contents = [types.Content(role="user", parts=[types.Part(text=context)])]
        text = ""
        for turn in range(MAX_TURNS):
            self._thinking(turn == 0, self._review)
            resp = await _gemini_call(model=gemini._model, contents=contents, config=config)
            cand = (resp.candidates or [None])[0]
            parts = list(getattr(getattr(cand, "content", None), "parts", None) or [])
            calls = [p.function_call for p in parts if getattr(p, "function_call", None)]
            if not calls:
                text = "".join(getattr(p, "text", None) or "" for p in parts).strip()
                break
            contents.append(cand.content)
            replies = []
            for fc in calls:
                content, is_error = self._call_tool(fc.name, dict(fc.args or {}))
                replies.append(types.Part(function_response=types.FunctionResponse(
                    name=fc.name, response={"error" if is_error else "result": as_text(content)})))
            contents.append(types.Content(role="user", parts=replies))
        reply, sources = _gemini_citations(text, labels, titles, passages)
        return self._finish(reply, sources, message, engine="gemini")

    def _finish(self, reply: str, sources: list, message: str, engine: str = "claude") -> dict:
        failed = not reply
        if not reply:
            reply = ("I couldn't finish that just now. Please try again in a moment"
                     + (" — and if this is urgent, call 998." if not self.emergency else ". If you are in danger, call 998 now."))
        if not failed:  # a failed turn in the history makes later replies apologise for it
            memory.save_turn(self.db, self.patient.id, message, reply, agents_used=json.dumps(["care_agent", engine]))
        return {
            "reply": reply,
            "sources": sources,
            "videos": knowledge.videos_for([s["url"] for s in sources]),
            "steps": self.steps,
            "proposals": self.proposals,
            "emergency": self.emergency,
            "agent": "claude-care-agent" if engine == "claude" else "gemini-care-agent",
        }


# ------------------------------------------------------------ helpers
GEMINI_CITING = """

Citing sources: search results come back labelled [S1], [S2]... Right after a sentence that uses one, write its label, e.g. "Drink small sips often. [S2]". Only use labels you were given; never invent sources."""


async def _gemini_call(**kw):
    """Gemini's free tier allows ~15 requests a minute; wait briefly and retry once on 429."""
    import asyncio
    for attempt in range(3):
        try:
            return await gemini._client.aio.models.generate_content(**kw)
        except Exception as exc:
            if getattr(exc, "code", None) != 429 or attempt == 2:
                raise
            m = re.search(r"retry in ([\d.]+)s", str(exc))
            await asyncio.sleep(min(float(m.group(1)) if m else 5.0, 20.0))


def _gemini_decl(tool: dict):
    from google.genai import types

    def conv(schema: dict) -> dict:
        out = {}
        t = schema.get("type")
        if isinstance(t, list):  # e.g. ["integer", "null"]
            t = next((x for x in t if x != "null"), "string")
        if t:
            out["type"] = t.upper()
        if "description" in schema:
            out["description"] = schema["description"]
        if "properties" in schema:
            out["properties"] = {k: conv(v) for k, v in schema["properties"].items()}
        if schema.get("required"):
            out["required"] = schema["required"]
        return out

    params = tool["input_schema"]
    return types.FunctionDeclaration(
        name=tool["name"], description=tool["description"],
        parameters=conv(params) if params.get("properties") else None,
    )


def _gemini_citations(text: str, labels: dict, titles: dict, passages: dict) -> tuple[str, list[dict]]:
    """Turn Gemini's [S2] labels into the same numbered [n] markers + sources as Claude's.

    Gemini sometimes writes plain [2] instead of [S2], so both are accepted; markers
    for sources it was never given are dropped. If it used a source without marking
    it, the sources it read are still listed, so the patient can see where the
    advice came from (and the matching videos)."""
    by_label = {n: url for url, n in labels.items()}
    order: dict[str, int] = {}

    def swap(m):
        marks = []
        for num in re.findall(r"\d+", m.group(0)):
            url = by_label.get(int(num))
            if url:
                n = order.setdefault(url, len(order) + 1)
                if f"[{n}]" not in marks:
                    marks.append(f"[{n}]")
        return "".join(marks)

    def repl(m):
        marks = swap(m)
        return (" " + marks) if marks and m.group(0)[0].isspace() else marks

    reply = re.sub(r"\s?\[\s*S?\d+(?:\s*[,;]\s*S?\d+)*\s*\]", repl, text or "")
    if not order:
        for url, _ in sorted(labels.items(), key=lambda kv: kv[1]):
            order[url] = len(order) + 1
    sources = [{"n": n, "title": titles[url], "url": url, "quotes": passages[url][:1]} for url, n in order.items()]
    return reply.strip(), sources


def _step(name: str, args: dict, detail: str) -> dict:
    if name in READ_LABELS:
        icon, title = READ_LABELS[name]
        kind = "review"
    elif name == "search_medical_guidance":
        icon, title, kind = "📚", f"Searched medical guidance: “{args.get('query', '')}”", "evidence"
    elif name == "remember_about_patient":
        icon, title, kind = "🧠", "Remembered this for next time", "memory"
    elif name in PROPOSE_KINDS:
        icon, title, kind = "✋", "Prepared a step for your approval", "proposal"
    elif name == "emergency_alert":
        icon, title, kind = "🚨", "Alerted your care circle", "emergency"
    else:
        icon, title, kind = "•", name, "review"
    return {"tool": name, "icon": icon, "title": title, "detail": detail, "kind": kind}


def _reply_with_citations(response) -> tuple[str, list[dict]]:
    """Join the reply text and turn Claude's citations into [n] markers + a source list."""
    sources: list[dict] = []
    index: dict[str, int] = {}
    parts: list[str] = []
    for block in response.content:
        if block.type != "text":
            continue
        parts.append(block.text)
        marks = []
        for c in getattr(block, "citations", None) or []:
            if getattr(c, "type", "") != "search_result_location":
                continue
            src = c.source
            if not str(src).startswith("http"):
                continue
            if src not in index:
                index[src] = len(sources) + 1
                sources.append({"n": index[src], "title": c.title or src, "url": src, "quotes": []})
            entry = sources[index[src] - 1]
            quote = (c.cited_text or "").strip()
            if quote and quote not in entry["quotes"]:
                entry["quotes"].append(quote)
            if index[src] not in marks:
                marks.append(index[src])
        if marks:
            parts.append("".join(f"[{m}]" for m in marks))
    return "".join(parts).strip(), sources


def _parse_dt(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", ""))
    except (TypeError, ValueError):
        return None


def serialize_action(a: AgentAction) -> dict:
    return {
        "id": a.id,
        "kind": a.kind,
        "summary": a.summary,
        "why": a.why,
        "details": json.loads(a.payload or "{}"),
        "status": a.status,
        "result": a.result,
        "created_at": a.created_at.isoformat() + "Z",
    }


def execute_action(db: Session, action: AgentAction) -> str:
    """Carry out an approved proposal. Returns a short result line."""
    p = json.loads(action.payload or "{}")
    patient = db.get(User, action.patient_id)
    if action.kind == "appointment":
        appt = appointment_service.book(
            db, patient_id=action.patient_id, scheduled_for=datetime.fromisoformat(p["datetime"]),
            department=p.get("department", "General"), reason=p.get("reason", ""),
        )
        return f"Booked: {appt.department} on {appt.scheduled_for:%a %d %b, %H:%M}"
    if action.kind == "carer_alert":
        sent = notification_service.notify_caregivers(
            db, patient_id=action.patient_id, title=f"Message from {patient.name if patient else 'your family member'}",
            body=p.get("message", ""), scope="safety",
        )
        return f"Sent to {len(sent)} family carer(s)" if sent else "No family carer is connected yet"
    if action.kind == "doctor_review":
        from backend.services import escalation_service

        escalation_service.raise_escalation(db, action.patient_id, action.patient_id, p.get("reason", "Review requested"))
        return "Your care team has been asked to review you"
    if action.kind == "symptom_log":
        patient_service.log_symptom(db, action.patient_id, p.get("description", ""), p.get("pain_level"))
        return "Saved to your record"
    raise ValueError(f"Unknown action {action.kind}")


def care_signals(db: Session, patient: User) -> dict:
    """Rule-based scan for things worth a look this week (works without AI)."""
    pid = patient.id
    signals: list[dict] = []
    missed = [l for l in medication_service.missed_doses(db, pid) if l.scheduled_for >= datetime.utcnow() - timedelta(days=7)]
    if len(missed) >= 2:
        names = sorted({l.medication.name for l in missed if l.medication})
        signals.append({"key": "missed_doses", "icon": "💊", "level": "attention",
                        "text": f"{len(missed)} missed doses this week ({', '.join(names)})"})
    pains = [s.pain_level for s in patient_service.recent_symptoms(db, pid, limit=6) if s.pain_level is not None]
    if len(pains) >= 4:
        recent, earlier = sum(pains[:3]) / 3, sum(pains[3:]) / len(pains[3:])
        if recent - earlier >= 1.5:
            signals.append({"key": "pain_rising", "icon": "📈", "level": "attention",
                            "text": f"Pain is rising: about {recent:.0f}/10 recently vs {earlier:.0f}/10 before"})
    rows = list(reversed(checkin_service.list_checkins(db, pid, limit=30)))
    if rows:
        for a in checkin_service.analyse(rows).get("alerts", []):
            if a.get("concerning"):
                signals.append({"key": f"checkin_{a.get('metric')}", "icon": "📷", "level": "attention", "text": a.get("message_en", "")})
    labs = db.scalars(select(LabResult).where(LabResult.patient_id == pid).order_by(LabResult.taken_at.desc()).limit(10)).all()
    flagged = [r for r in labs if r.status != "normal"]
    if flagged:
        signals.append({"key": "labs", "icon": "🧪", "level": "attention",
                        "text": "Lab results outside range: " + ", ".join(f"{r.test_name} ({r.status})" for r in flagged[:3])})
    risk = risk_service.compute_risk(db, pid)
    upcoming = appointment_service.list_appointments(db, pid, upcoming_only=True)
    if risk.get("level") in ("high", "watch") and not upcoming:
        signals.append({"key": "no_followup", "icon": "📅", "level": "attention",
                        "text": f"Care-team risk is {risk.get('level')} and no visit is booked"})
    if not signals:
        signals.append({"key": "all_good", "icon": "✅", "level": "good", "text": "Nothing worrying found in medicines, pain, check-ins or labs this week"})
    return {"signals": signals, "risk": risk}
