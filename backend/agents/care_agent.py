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
from datetime import datetime, timedelta

import anthropic
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.ai import knowledge, memory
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
- Health facts must come from the reference library. Before stating any medical fact, threshold, dose or safety advice, call search_medical_guidance and rely on the passages it returns; they are cited automatically. If the library has nothing relevant, say plainly that you don't have a vetted source for that and suggest asking their doctor or pharmacist. You may still be warm and practical without a source, but do not present unsourced medical claims.
- You support, you don't diagnose. Never tell someone they have a condition and never change or stop a medicine dose; suggest discussing it with their doctor or pharmacist.
- Changes need the patient's approval. To book a visit, alert the family carer, ask the doctor to review, or log a symptom, use the matching propose_ tool. It does not happen yet: tell the patient it is waiting for them to tap Confirm, and never say it is done.
- Emergencies come first. If something sounds like a possible emergency (chest pain, stroke signs, a fall with a head or hip injury or not being able to get up, severe breathing difficulty, fainting, very low blood sugar with confusion), call emergency_alert straight away, then tell them to call 998 for an ambulance in the UAE (or 999), and give the key safety steps from the library.
- Medicines: when the patient asks about a medicine, a new symptom that could be a side effect, or adding something (a painkiller, a supplement, grapefruit), call check_medicine_safety and explain any warnings from the library in plain words.
- Memory: when the patient tells you something lasting that will help future care (who they live with, a preference like morning visits, a goal, something they find hard), save it with remember_about_patient. Never save passwords, ID numbers or other sensitive numbers. Use what you remember naturally.
- The library uses UK sources: where they mention 999 or NHS 111, use 998 (ambulance) or the patient's doctor or care team instead.

Style: the reader may be in their 70s or 80s. Use short sentences and plain words, no jargon, no tables. Lead with the answer, then at most a few short points. Use the patient's first name now and then. Be kind and calm."""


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
        """One patient message through the agent. None means Claude is unavailable.
        With ``review`` (from care_signals) the agent runs a proactive care review instead."""
        client = ai._claude
        if client is None:
            return None
        history = memory.format_history(memory.load_history(self.db, self.patient.id))
        remembered = self.db.scalars(
            select(AgentMemory).where(AgentMemory.patient_id == self.patient.id).order_by(AgentMemory.created_at).limit(30)
        ).all()
        notes = "\n".join(f"- {r.fact}" for r in remembered) or "(nothing yet)"
        first_name = (self.patient.name or "").split(" ")[0]
        context = (
            f"Patient: {first_name} ({patient_service.patient_summary(self.patient)})\n"
            f"Today (UTC): {datetime.utcnow():%A %d %B %Y, %H:%M}\n"
            f"What you remember about them:\n{notes}\n\n"
            f"Earlier conversation:\n{history}\n\n"
            + (
                "PROACTIVE CARE REVIEW. The patient tapped 'Review my week'. The app found these signals "
                f"in their record:\n{json.dumps(review['signals'], indent=1)}\n"
                "Check the record tools for the signals that matter, explain in a few short points what looks "
                "good and what needs attention (with cited guidance), and propose at most 2 helpful next steps. "
                "If nothing needs attention, say so warmly and suggest one small healthy habit."
                if review else f"Patient's message: {message}"
            )
        )
        messages: list = [{"role": "user", "content": context}]
        response = None
        for _ in range(MAX_TURNS):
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
                return None if response is None else self._finish(None, message)

            if response.stop_reason == "refusal":
                return self._finish(None, message)
            # Keep the assistant turn exactly as returned (thinking blocks included).
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason != "tool_use":
                break

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                try:
                    content, detail = self._run_tool(block.name, dict(block.input or {}))
                    is_error = isinstance(content, str) and content.startswith("Error:")
                except Exception as exc:  # a broken tool must not break the chat
                    logger.exception("Tool %s failed", block.name)
                    content, detail, is_error = f"Error: {exc.__class__.__name__}", "Couldn't read this part", True
                self.steps.append(_step(block.name, block.input or {}, detail))
                is_blocks = isinstance(content, list) and content and all(isinstance(b, dict) and "type" in b for b in content)
                if not isinstance(content, str) and not is_blocks:
                    content = json.dumps(content, default=str)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": content, **({"is_error": True} if is_error else {})})
            messages.append({"role": "user", "content": results})
        return self._finish(response, message)

    def _finish(self, response, message: str) -> dict:
        reply, sources = _reply_with_citations(response) if response is not None else ("", [])
        if not reply:
            reply = ("I couldn't finish that just now. Please try again in a moment"
                     + (" — and if this is urgent, call 998." if not self.emergency else ". If you are in danger, call 998 now."))
        memory.save_turn(self.db, self.patient.id, message, reply, agents_used=json.dumps(["care_agent"]))
        return {
            "reply": reply,
            "sources": sources,
            "videos": knowledge.videos_for([s["url"] for s in sources]),
            "steps": self.steps,
            "proposals": self.proposals,
            "emergency": self.emergency,
            "agent": "claude-care-agent",
        }


# ------------------------------------------------------------ helpers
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
