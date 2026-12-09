"""Patient auth, profile, dashboard, symptom logging, and privacy controls."""
import secrets
import threading
import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import AccessLog, CareInvite, CareLink, User, UserRole
from backend.utils.access import current_user
from backend.schemas import (
    LoginRequest,
    PatientDashboard,
    SymptomCreate,
    SymptomOut,
    Token,
    UserCreate,
    UserOut,
)
from backend.services import (
    appointment_service,
    medication_service,
    patient_service,
)
from backend.utils.security import (
    create_access_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/patients", tags=["patients"])


# ---------------------------------------------------------------- sign-in safety
# Failed sign-ins per email (in memory; resets when the server restarts).
_fails: dict[str, list[float]] = {}
_locked: dict[str, float] = {}
_lock = threading.Lock()


def _check_locked(email: str) -> None:
    with _lock:
        until = _locked.get(email, 0)
    if until > time.time():
        minutes = max(1, round((until - time.time()) / 60))
        raise HTTPException(
            status_code=429,
            detail=f"Too many wrong passwords. For your safety, sign-in is paused for {minutes} min.",
        )


def _record_fail(email: str) -> None:
    window = settings.login_lock_minutes * 60
    now = time.time()
    with _lock:
        recent = [t for t in _fails.get(email, []) if now - t < window] + [now]
        _fails[email] = recent
        if len(recent) >= settings.login_max_failures:
            _locked[email] = now + window
            _fails.pop(email, None)


def _clear_fails(email: str) -> None:
    with _lock:
        _fails.pop(email, None)
        _locked.pop(email, None)


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: UserCreate, db: Session = Depends(get_db)):
    if payload.role == UserRole.provider:
        code = settings.provider_invite_code
        if not code or not secrets.compare_digest(payload.invite_code or "", code):
            raise HTTPException(
                status_code=403,
                detail="Doctor accounts are created by your clinic. Ask your clinic admin for an invite code.",
            )
    email = payload.email.lower()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(
        name=payload.name,
        email=email,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        date_of_birth=payload.date_of_birth,
        conditions=payload.conditions,
        accessibility_needs=payload.accessibility_needs,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.lower()
    _check_locked(email)
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        _record_fail(email)
        # Same message whether the email exists or not (no account guessing).
        raise HTTPException(status_code=401, detail="Email or password is not right.")
    _clear_fails(email)
    token = create_access_token(user.id, extra={"role": user.role.value})
    return Token(access_token=token, user=user)


@router.get("/{patient_id}", response_model=UserOut)
def get_profile(patient_id: int, db: Session = Depends(get_db)):
    patient = patient_service.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


@router.get("/{patient_id}/dashboard", response_model=PatientDashboard)
def dashboard(patient_id: int, db: Session = Depends(get_db)):
    patient = patient_service.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return PatientDashboard(
        patient=patient,
        medications=medication_service.list_medications(db, patient_id),
        appointments=appointment_service.list_appointments(
            db, patient_id, upcoming_only=True
        ),
        recent_symptoms=patient_service.recent_symptoms(db, patient_id),
        adherence_rate=medication_service.adherence_rate(db, patient_id),
    )


@router.post("/symptoms", response_model=SymptomOut, status_code=201)
def log_symptom(payload: SymptomCreate, db: Session = Depends(get_db)):
    if not patient_service.get_patient(db, payload.patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient_service.log_symptom(
        db, payload.patient_id, payload.description, payload.pain_level
    )


# ------------------------------------------------------------ privacy controls
SCOPES = {"medications", "appointments", "symptoms", "safety"}


class InviteCreate(BaseModel):
    scopes: list[str] = Field(default_factory=lambda: sorted(SCOPES))


def _require_self_patient(request: Request, patient_id: int):
    me = current_user(request)
    if me.role != UserRole.patient or me.id != patient_id:
        raise HTTPException(status_code=403, detail="Only the patient can change who has access.")
    return me


@router.post("/{patient_id}/carer-invites", status_code=201)
def create_carer_invite(patient_id: int, payload: InviteCreate, request: Request, db: Session = Depends(get_db)):
    """The patient creates a one-time code to give a family carer access."""
    _require_self_patient(request, patient_id)
    scopes = [s for s in payload.scopes if s in SCOPES]
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no look-alike characters
    code = "".join(secrets.choice(alphabet) for _ in range(8))
    invite = CareInvite(
        code=code, patient_id=patient_id, scopes=",".join(scopes),
        expires_at=datetime.utcnow() + timedelta(hours=48),
    )
    db.add(invite)
    db.commit()
    return {"code": code, "scopes": scopes, "expires_at": invite.expires_at.isoformat() + "Z"}


@router.get("/{patient_id}/carers")
def list_carers(patient_id: int, db: Session = Depends(get_db)):
    rows = db.execute(
        select(CareLink, User).join(User, User.id == CareLink.caregiver_id).where(CareLink.patient_id == patient_id)
    ).all()
    return [
        {"caregiver_id": u.id, "name": u.name, "scopes": [s for s in (link.scopes or "").split(",") if s],
         "since": link.created_at.isoformat() + "Z"}
        for link, u in rows
    ]


@router.delete("/{patient_id}/carers/{carer_id}")
def remove_carer(patient_id: int, carer_id: int, request: Request, db: Session = Depends(get_db)):
    _require_self_patient(request, patient_id)
    link = db.scalar(select(CareLink).where(CareLink.patient_id == patient_id, CareLink.caregiver_id == carer_id))
    if not link:
        raise HTTPException(status_code=404, detail="That carer does not have access.")
    db.delete(link)
    db.commit()
    return {"ok": True}


@router.get("/{patient_id}/access-log")
def access_log(patient_id: int, request: Request, db: Session = Depends(get_db)):
    """Who opened this patient's record recently (carers and doctors)."""
    me = current_user(request)
    if me.role == UserRole.caregiver:
        raise HTTPException(status_code=403, detail="Only the patient and their doctors can see this.")
    rows = db.execute(
        select(AccessLog, User).join(User, User.id == AccessLog.viewer_id)
        .where(AccessLog.patient_id == patient_id).order_by(AccessLog.at.desc()).limit(50)
    ).all()
    return [
        {"name": u.name, "role": log.viewer_role, "what": log.what, "at": log.at.isoformat() + "Z"}
        for log, u in rows
    ]
