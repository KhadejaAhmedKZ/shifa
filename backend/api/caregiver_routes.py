"""Caregiver endpoints — permission-gated patient overview and notifications."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import CareInvite, CareLink, User, UserRole
from backend.utils.access import current_user

from backend.ai.llm import ai
from backend.database import get_db
from backend.schemas import CareLinkCreate, NotificationOut
from backend.services import (
    appointment_service,
    escalation_service,
    medication_service,
    notification_service,
    patient_service,
)

router = APIRouter(prefix="/caregivers", tags=["caregivers"])


class EscalationCreate(BaseModel):
    caregiver_id: int
    patient_id: int
    reason: str = Field(min_length=3, max_length=400)


class JoinRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)


@router.post("/join", status_code=201)
def join_with_code(payload: JoinRequest, request: Request, db: Session = Depends(get_db)):
    """A carer enters the one-time code their family member created."""
    me = current_user(request)
    if me.role != UserRole.caregiver:
        raise HTTPException(status_code=403, detail="Only Primary Carer accounts can join with a code.")
    code = payload.code.strip().upper().replace(" ", "").replace("-", "")
    invite = db.scalar(select(CareInvite).where(CareInvite.code == code))
    if not invite or invite.used_by or invite.expires_at < datetime.utcnow():
        raise HTTPException(status_code=404, detail="That code is not valid or has expired. Ask for a new one.")
    scopes = [x for x in invite.scopes.split(",") if x]
    link = patient_service.link_caregiver(db, me.id, invite.patient_id, scopes)
    invite.used_by = me.id
    db.commit()
    patient = db.get(User, invite.patient_id)
    return {"patient_id": invite.patient_id, "name": patient.name if patient else "", "scopes": link.scopes}


@router.get("/{caregiver_id}/patients")
def my_patients(caregiver_id: int, db: Session = Depends(get_db)):
    """Only the patients who gave this carer access."""
    rows = db.execute(
        select(CareLink, User).join(User, User.id == CareLink.patient_id).where(CareLink.caregiver_id == caregiver_id)
    ).all()
    return [{"id": u.id, "name": u.name, "scopes": [x for x in (l.scopes or "").split(",") if x]} for l, u in rows]


@router.post("/link", status_code=201)
def link(payload: CareLinkCreate, request: Request, db: Session = Depends(get_db)):
    """The PATIENT grants (or changes) a carer's access. Carers use /join."""
    if current_user(request).role != UserRole.patient:
        raise HTTPException(status_code=403, detail="Only the patient can change what a carer sees.")
    if not patient_service.get_patient(db, payload.patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    link = patient_service.link_caregiver(
        db, payload.caregiver_id, payload.patient_id, payload.scopes
    )
    return {"id": link.id, "scopes": link.scopes}


@router.get("/{caregiver_id}/patients/{patient_id}/overview")
def overview(caregiver_id: int, patient_id: int, db: Session = Depends(get_db)):
    patient = patient_service.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    scopes = patient_service.caregiver_scopes(db, caregiver_id, patient_id)
    if not scopes:
        raise HTTPException(
            status_code=403, detail="No permission to view this patient"
        )

    overview: dict = {"patient": {"id": patient.id, "name": patient.name}}
    if "medications" in scopes:
        overview["adherence_rate"] = medication_service.adherence_rate(db, patient_id)
        overview["missed_doses"] = len(medication_service.missed_doses(db, patient_id))
    if "appointments" in scopes:
        appts = appointment_service.list_appointments(db, patient_id, upcoming_only=True)
        overview["upcoming_appointments"] = [
            {"department": a.department, "when": a.scheduled_for.isoformat()}
            for a in appts
        ]
    if "symptoms" in scopes:
        overview["recent_symptoms"] = [
            {"description": s.description, "pain_level": s.pain_level}
            for s in patient_service.recent_symptoms(db, patient_id)
        ]
    return overview


@router.get("/{caregiver_id}/notifications", response_model=list[NotificationOut])
def notifications(caregiver_id: int, db: Session = Depends(get_db)):
    return notification_service.list_notifications(db, caregiver_id)


@router.post("/escalations", status_code=201)
def raise_escalation(payload: EscalationCreate, db: Session = Depends(get_db)):
    """Caregiver requests an urgent provider review of their patient."""
    if not patient_service.get_patient(db, payload.patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    scopes = patient_service.caregiver_scopes(db, payload.caregiver_id, payload.patient_id)
    if not scopes:
        raise HTTPException(status_code=403, detail="No permission for this patient")
    esc = escalation_service.raise_escalation(
        db, payload.caregiver_id, payload.patient_id, payload.reason.strip()
    )
    return {"id": esc.id, "status": esc.status.value}


@router.get("/{caregiver_id}/patients/{patient_id}/education")
async def education(caregiver_id: int, patient_id: int, db: Session = Depends(get_db)):
    """AI guide for the caregiver: what's normal for this patient right now,
    condition facts, and the red flags that genuinely warrant concern."""
    patient = patient_service.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    scopes = patient_service.caregiver_scopes(db, caregiver_id, patient_id)
    if not scopes:
        raise HTTPException(status_code=403, detail="No permission for this patient")

    # Conditions and symptoms are only used if the patient shared "symptoms" (item 14).
    if "symptoms" in scopes:
        symptoms = patient_service.recent_symptoms(db, patient_id)
        symptom_text = (
            "; ".join(
                f"{s.description} (pain {s.pain_level}/10)" if s.pain_level is not None else s.description
                for s in symptoms
            )
            or "none recorded recently"
        )
        about = (f"They care for a patient with: {patient.conditions or 'no recorded conditions'}. "
                 f"Recent symptoms: {symptom_text}.\n\n")
    else:
        about = ("The patient has not shared their conditions or symptoms with this carer, so give "
                 "general guidance for caring for an older adult at home and do not guess any condition.\n\n")
    prompt = (
        "You are writing for a worried PRIMARY CARER — a trusted family member or support person (not a clinician). "
        + about +
        "Write a short, warm, plain-language guide in markdown with exactly these sections:\n"
        "## Is this normal?\n(reassure honestly: which of these feelings/symptoms are "
        "expected for this condition and recovery stage)\n"
        "## About the condition\n(3 short facts that help them understand what the patient "
        "is going through)\n"
        "## When to actually worry\n(3-4 specific red flags that mean call a doctor)\n"
        "## How you can help today\n(2-3 practical things)\n\n"
        "Keep it under 250 words total. Do not diagnose. Be kind and specific."
    )
    guide = await ai.generate(prompt, temperature=0.4)
    return {"patient_id": patient_id, "guide": guide}
