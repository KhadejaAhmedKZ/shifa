"""Care Agent API: Claude with tools, cited guidance, and approve-before-acting."""
import asyncio
import json
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.care_agent import CareAgent, care_signals, execute_action, serialize_action
from backend.agents.safety_agent import _looks_critical
from backend.ai import knowledge
from backend.database import SessionLocal, get_db
from backend.models import AgentAction, AgentMemory, UserRole
from backend.services import notification_service, patient_service
from backend.utils.access import current_user

logger = logging.getLogger("sanadi.agent_routes")
router = APIRouter(prefix="/agent", tags=["care agent"])


class AgentRun(BaseModel):
    patient_id: int
    message: str = Field(min_length=1, max_length=2000)


def _start_run(req: AgentRun, request: Request, db: Session) -> tuple[CareAgent, str]:
    if current_user(request).role != UserRole.patient:
        raise HTTPException(status_code=403, detail="The care agent talks with the patient.")
    patient = patient_service.get_patient(db, req.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return CareAgent(db, patient), req.message.strip()


async def _do_run(agent: CareAgent, message: str, db: Session) -> dict:
    # Offline safety net: critical phrases alert the care circle before any AI call.
    if _looks_critical(message):
        sent = notification_service.notify_caregivers(
            db, patient_id=agent.patient.id, title="🚨 Urgent: possible emergency",
            body=f"{agent.patient.name} reported: “{message}”", scope="safety",
        )
        agent.emergency = True
        step = {"tool": "safety_screen", "icon": "🚨", "title": "Safety check flagged this as urgent",
                "detail": f"Alerted {len(sent)} family carer(s) now", "kind": "emergency"}
        agent.steps.append(step)
        agent._emit({"type": "tool", "state": "done", "i": 0, "step": step})
    result = await agent.run(message)
    if result is None:
        raise HTTPException(status_code=503, detail="The care agent is offline right now.")
    return result


def _stream(agent: CareAgent, work, db: Session) -> StreamingResponse:
    """Run the agent and send each step the moment it happens, as one JSON object per line.

    Events: thinking {text} · tool {state: running|done, i, text|step} · result {result} · error {status, detail}.
    """
    queue: asyncio.Queue = asyncio.Queue()
    agent.on_event = queue.put_nowait

    async def runner():
        try:
            queue.put_nowait({"type": "result", "result": await work})
        except HTTPException as exc:
            queue.put_nowait({"type": "error", "status": exc.status_code, "detail": exc.detail})
        except Exception:  # never leave the page waiting
            logger.exception("Streaming agent run failed")
            queue.put_nowait({"type": "error", "status": 500, "detail": "The care agent hit a problem. Please try again."})

    async def lines():
        task = asyncio.create_task(runner())
        try:
            while True:
                event = await queue.get()
                yield json.dumps(event, default=str) + "\n"
                if event["type"] in ("result", "error"):
                    break
        finally:
            if not task.done():
                task.cancel()
            db.close()  # this session belongs to the stream, not the request

    return StreamingResponse(lines(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/run")
async def run(req: AgentRun, request: Request, db: Session = Depends(get_db)):
    agent, message = _start_run(req, request, db)
    return await _do_run(agent, message, db)


@router.post("/run/stream")
async def run_stream(req: AgentRun, request: Request):
    """Same as /run, but the steps arrive live while the agent works."""
    db = SessionLocal()  # the request's own session closes before a stream is sent
    try:
        agent, message = _start_run(req, request, db)
    except Exception:
        db.close()
        raise
    return _stream(agent, _do_run(agent, message, db), db)


class ReviewRun(BaseModel):
    patient_id: int


def _start_review(req: ReviewRun, request: Request, db: Session) -> CareAgent:
    if current_user(request).role != UserRole.patient:
        raise HTTPException(status_code=403, detail="The care review is for the patient.")
    patient = patient_service.get_patient(db, req.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return CareAgent(db, patient)


async def _do_review(agent: CareAgent, db: Session) -> dict:
    """Proactive weekly review: rules find signals, the agent explains them with sources."""
    found = care_signals(db, agent.patient)
    result = await agent.run("(Weekly care review)", review=found)
    if result is None:  # offline: the rule-based findings still help
        attention = [s for s in found["signals"] if s["level"] == "attention"]
        result = {
            "reply": ("Here's what I noticed this week. " + " ".join(s["text"] + "." for s in attention)
                      + " You may want to mention these to your doctor.") if attention
                     else "Your week looks steady — well done. Keep up your exercises and medicines.",
            "sources": [], "videos": [], "steps": [], "proposals": [], "emergency": False, "agent": "rules-only",
        }
        # Not cited by an AI, but still point to the matching vetted pages.
        seen: list = []
        for s in attention:
            for e in knowledge.search(s["text"], k=1):
                if e.source not in [x.source for x in seen]:
                    seen.append(e)
        result["sources"] = [{"n": i + 1, "title": e.title, "url": e.source, "quotes": []} for i, e in enumerate(seen[:3])]
        result["videos"] = knowledge.videos_for([e.source for e in seen])
    result["signals"] = found["signals"]
    return result


@router.post("/review")
async def review(req: ReviewRun, request: Request, db: Session = Depends(get_db)):
    return await _do_review(_start_review(req, request, db), db)


@router.post("/review/stream")
async def review_stream(req: ReviewRun, request: Request):
    db = SessionLocal()
    try:
        agent = _start_review(req, request, db)
    except Exception:
        db.close()
        raise
    return _stream(agent, _do_review(agent, db), db)


@router.get("/memory/{patient_id}")
def memories(patient_id: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(AgentMemory).where(AgentMemory.patient_id == patient_id).order_by(AgentMemory.created_at.desc())).all()
    return [{"id": m.id, "fact": m.fact, "created_at": m.created_at.isoformat() + "Z"} for m in rows]


@router.delete("/memory/{memory_id}")
def forget(memory_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request)
    row = db.get(AgentMemory, memory_id)
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    if me.role != UserRole.patient or me.id != row.patient_id:
        raise HTTPException(status_code=403, detail="Only the patient can change what Sanadi remembers.")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.get("/proactive/{patient_id}")
def proactive_suggestions(patient_id: int, request: Request, db: Session = Depends(get_db)):
    """What Sanadi noticed by itself. Opening the app triggers a fresh scan."""
    from backend.agents import proactive

    me = current_user(request)
    patient = patient_service.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    if me.role == UserRole.patient and me.id == patient_id:
        proactive.scan_patient(db, patient, notify=False)  # they're looking right now
    return {"suggestions": proactive.proactive_feed(db, patient_id), "checked_at": datetime.utcnow().isoformat() + "Z"}


@router.get("/actions/{patient_id}")
def actions(patient_id: int, status: str = "pending", db: Session = Depends(get_db)):
    q = select(AgentAction).where(AgentAction.patient_id == patient_id)
    if status != "all":
        q = q.where(AgentAction.status == status)
    rows = db.scalars(q.order_by(AgentAction.created_at.desc()).limit(30)).all()
    return [serialize_action(a) for a in rows]


def _decide(action_id: int, request: Request, db: Session) -> AgentAction:
    me = current_user(request)
    action = db.get(AgentAction, action_id)
    if not action:
        raise HTTPException(status_code=404, detail="Not found")
    if me.role != UserRole.patient or me.id != action.patient_id:
        raise HTTPException(status_code=403, detail="Only the patient can approve this.")
    if action.status != "pending":
        raise HTTPException(status_code=409, detail="This step was already handled.")
    return action


@router.post("/actions/{action_id}/confirm")
def confirm(action_id: int, request: Request, db: Session = Depends(get_db)):
    action = _decide(action_id, request, db)
    try:
        action.result = execute_action(db, action)[:300]
        action.status = "done"
    except Exception as exc:  # report, don't crash
        action.status, action.result = "failed", f"Couldn't complete: {exc.__class__.__name__}"
    action.decided_at = datetime.utcnow()
    db.commit()
    return serialize_action(action)


@router.post("/actions/{action_id}/decline")
def decline(action_id: int, request: Request, db: Session = Depends(get_db)):
    action = _decide(action_id, request, db)
    action.status, action.result, action.decided_at = "declined", "You chose not to do this", datetime.utcnow()
    db.commit()
    return serialize_action(action)


@router.get("/library")
def library():
    """The reference library's sources, for transparency."""
    meta, entries = knowledge.library()
    return {**meta, "sources": [{"title": e.title, "org": e.org, "url": e.source, "videos": list(e.videos)} for e in entries]}
