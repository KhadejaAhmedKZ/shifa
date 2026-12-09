"""Care Agent API: Claude with tools, cited guidance, and approve-before-acting."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.care_agent import CareAgent, execute_action, serialize_action
from backend.agents.safety_agent import _looks_critical
from backend.ai import knowledge
from backend.database import get_db
from backend.models import AgentAction, UserRole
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
    return {**meta, "sources": [{"title": e.title, "org": e.org, "url": e.source} for e in entries]}
