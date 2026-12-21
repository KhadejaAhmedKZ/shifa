"""Patient auth, profile, dashboard, symptom logging, and privacy controls."""
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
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
from backend.services import audit, auth_security, sessions
from backend.utils.security import (
    create_step_token,
    hash_password,
    verify_and_upgrade,
    verify_password,
)

router = APIRouter(prefix="/patients", tags=["patients"])


# Sign-in safety (lockout, password rules, MFA) lives in auth_security; the
# lockout is stored in the database so a restart does not reset it.
LOGIN_FAILED = "Email or password is not right."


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
    db.flush()
    from backend.services.account_service import record_consent

    record_consent(db, user.id)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.email.lower()
    keys = auth_security.throttle_keys(email, auth_security.client_ip(request))
    minutes = auth_security.locked_minutes(db, keys)
    if minutes:
        audit.record(db, "signin.locked", detail=audit.email_ref(email), outcome="denied")
        db.commit()
        raise HTTPException(
            status_code=429,
            detail=f"Too many wrong tries. For your safety, sign-in is paused for {minutes} min.",
        )
    user = db.query(User).filter(User.email == email).first()
    if user:
        ok, new_hash = verify_and_upgrade(payload.password, user.hashed_password)
    else:
        verify_password(payload.password, _DUMMY_HASH)  # same time cost as a real check
        ok, new_hash = False, None
    if not ok:
        audit.record(db, "signin.failure", actor_id=user.id if user else None,
                     detail=audit.email_ref(email), outcome="denied")
        auth_security.record_failure(db, keys)
        # Same message whether the email exists or not (no account guessing).
        raise HTTPException(status_code=401, detail=LOGIN_FAILED)
    if new_hash:
        user.hashed_password = new_hash  # re-hash old passwords at sign-in
    audit.record(db, "signin.success", actor_id=user.id, detail="password")
    auth_security.clear_failures(db, keys)
    return finish_password_step(db, user, request, response)


# A fixed hash of a made-up password that no account uses. Stored ready-made because
# hashing it at start-up slowed the server's wake-up; a test keeps its cost current.
_DUMMY_HASH = "$bcrypt-sha256$v=2,t=2b,r=12$O9y7tGfQGGW4DJUoW8kKLu$BevZbmBwqQ2JJFnQ5HHfww7uX4i0nce"


def finish_password_step(db: Session, user: User, request: Request, response: Response) -> Token:
    """After a correct password: ask for the second step, or sign in."""
    from backend.models import UserMFA

    mfa = db.get(UserMFA, user.id)
    db.commit()
    if mfa and mfa.enabled:
        return Token(mfa_required=True, mfa_token=create_step_token(user.id, "mfa"))
    if auth_security.mfa_required_for(user.role.value):
        return Token(mfa_setup_required=True, mfa_token=create_step_token(user.id, "mfa-setup", 15))
    return sessions.start(db, user, request, response)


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
    scopes: list[str] = Field(default_factory=lambda: sorted(SCOPES), max_length=10)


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


@router.get("/{patient_id}/care-team")
def care_team_view(patient_id: int, db: Session = Depends(get_db)):
    """The doctors on this patient's care team, and every emergency access."""
    from backend.services import care_team

    return care_team.care_team(db, patient_id)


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
