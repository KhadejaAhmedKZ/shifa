"""Care Agent API: Claude with tools, cited guidance, and approve-before-acting."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.care_agent import CareAgent, care_signals, execute_action, serialize_action
from backend.agents.safety_agent import _looks_critical
from backend.ai import knowledge
from backend.database import get_db
from backend.models import AgentAction, AgentMemory, UserRole
from backend.services import notification_service, patient_service
from backend.utils.access import current_user

router = APIRouter(prefix="/agent", tags=["care agent"])


class AgentRun(BaseModel):
    patient_id: int
    message: str = Field(min_length=1, max_length=2000)


@router.post("/run")
async def run(req: AgentRun, request: Request, db: Session = Depends(get_db)):
    if current_user(request).role != UserRole.patient:
        raise HTTPException(status_code=403, detail="The care agent talks with the patient.")
    patient = patient_service.get_patient(db, req.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    message = req.message.strip()
    agent = CareAgent(db, patient)
    # Offline safety net: critical phrases alert the care circle before any AI call.
    if _looks_critical(message):
        sent = notification_service.notify_caregivers(
            db, patient_id=patient.id, title="🚨 Urgent: possible emergency",
            body=f"{patient.name} reported: “{message}”", scope="safety",
        )
        agent.emergency = True
        agent.steps.append({"tool": "safety_screen", "icon": "🚨", "title": "Safety check flagged this as urgent",
                            "detail": f"Alerted {len(sent)} family carer(s) now", "kind": "emergency"})
    result = await agent.run(message)
    if result is None:
        raise HTTPException(status_code=503, detail="The care agent is offline right now.")
    return result


class ReviewRun(BaseModel):
    patient_id: int


@router.post("/review")
async def review(req: ReviewRun, request: Request, db: Session = Depends(get_db)):
    """Proactive weekly review: rules find signals, the agent explains them with sources."""
    if current_user(request).role != UserRole.patient:
        raise HTTPException(status_code=403, detail="The care review is for the patient.")
    patient = patient_service.get_patient(db, req.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    found = care_signals(db, patient)
    result = await CareAgent(db, patient).run("(Weekly care review)", review=found)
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
