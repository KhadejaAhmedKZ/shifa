"""Who may call which endpoint, and whose records they may see.

One app-wide dependency so every route is protected, including new ones:

* Every request needs a valid sign-in token, except the PUBLIC paths below.
* A patient sees only their own records.
* A Primary Carer sees only patients who linked them (CareLink).
* Doctors (providers) may see any patient; doctor-only areas refuse others.
* Records reached by their own id (appointment, booking, delivery, check-in…)
  are traced back to their patient and checked the same way.
* Ids sent in the request body (patient_id, caregiver_id, provider_id) are
  checked too, so nobody can act "as" someone else.
* When a carer or doctor opens a patient's record it is written to the
  patient's access log (shown on their Privacy page).
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace
from datetime import datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import select

from backend.database import SessionLocal
from backend.models import (
    AccessLog,
    AgentAction,
    AgentMemory,
    Appointment,
    BodyAssessment,
    CareLink,
    CheckIn,
    EmergencyEvent,
    Escalation,
    ExternalBooking,
    MedicationDelivery,
    User,
    UserRole,
)
from backend.utils.security import decode_token

# Open to everyone (sign-in itself, health checks, public catalogues, and the
# VitalLens proxy, which the camera library calls without our header).
PUBLIC_EXACT = {
    "/", "/health", "/docs", "/redoc", "/openapi.json",
    "/patients/login", "/patients/register",
    "/checkin/config", "/care-market/providers", "/care/modules", "/exercise/exercises",
}
PUBLIC_PREFIX = ("/docs/", "/checkin/vitallens/")

# Areas only doctors may use.
PROVIDER_ONLY = (re.compile(r"^/providers/"), re.compile(r"^/analytics/population$"))

# Records reached by their own id → the model that holds their patient_id.
OWNED_BY_PATIENT = {
    "appointment_id": Appointment,
    "assessment_id": BodyAssessment,
    "booking_id": ExternalBooking,
    "delivery_id": MedicationDelivery,
    "escalation_id": Escalation,
    "event_id": EmergencyEvent,
    "checkin_id": CheckIn,
    "action_id": AgentAction,
    "memory_id": AgentMemory,
}

LOG_EVERY = timedelta(minutes=10)


def _deny(status: int, detail: str):
    raise HTTPException(status_code=status, detail=detail)


def _is_public(path: str) -> bool:
    return path in PUBLIC_EXACT or path.startswith(PUBLIC_PREFIX)


def _ints(*values) -> set[int]:
    out = set()
    for v in values:
        try:
            if v is not None and str(v).strip() != "":
                out.add(int(v))
        except (TypeError, ValueError):
            pass
    return out


def can_see_patient(db, user: User, patient_id: int) -> bool:
    if user.role == UserRole.provider:
        return True
    if user.role == UserRole.patient:
        return user.id == patient_id
    return db.scalar(
        select(CareLink.id).where(CareLink.caregiver_id == user.id, CareLink.patient_id == patient_id)
    ) is not None


def _log_view(db, user: User, patient_id: int, path: str) -> None:
    if user.role == UserRole.patient:
        return
    recent = db.scalar(
        select(AccessLog.id).where(
            AccessLog.patient_id == patient_id,
            AccessLog.viewer_id == user.id,
            AccessLog.at >= datetime.utcnow() - LOG_EVERY,
        )
    )
    if recent:
        return
    area = path.strip("/").split("/")[0].replace("-", " ") or "record"
    db.add(AccessLog(patient_id=patient_id, viewer_id=user.id, viewer_role=user.role.value, what=area[:120]))
    db.commit()


async def authorize(request: Request) -> None:
    """App-wide dependency: authenticate, then check access to every id."""
    path = request.url.path
    if request.method == "OPTIONS" or _is_public(path):
        return

    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.lower().startswith("bearer ") else ""
    claims = decode_token(token) if token else None
    if not claims or "sub" not in claims:
        _deny(401, "Please sign in again — your session has ended.")

    db = SessionLocal()
    try:
        user = db.get(User, int(claims["sub"]))
        if not user:
            _deny(401, "Please sign in again — your session has ended.")
        # A plain snapshot: the DB session closes before the route runs.
        request.state.user = SimpleNamespace(id=user.id, role=user.role, name=user.name, email=user.email)

        if any(rx.search(path) for rx in PROVIDER_ONLY) and user.role != UserRole.provider:
            _deny(403, "This area is for doctors only.")

        params = dict(request.path_params)
        body: dict = {}
        if request.method in ("POST", "PUT", "PATCH") and "json" in request.headers.get("content-type", ""):
            try:
                raw = await request.body()
                parsed = json.loads(raw) if raw else {}
                body = parsed if isinstance(parsed, dict) else {}
            except ValueError:
                body = {}

        # Acting as someone else?
        if user.role == UserRole.caregiver:
            for cid in _ints(params.get("caregiver_id"), body.get("caregiver_id")):
                if cid != user.id:
                    _deny(403, "You can only act as yourself.")
        elif "caregiver_id" in params:
            _deny(403, "This area is for Primary Carers.")
        for pid in _ints(body.get("provider_id")):
            if user.role != UserRole.provider or pid != user.id:
                _deny(403, "You can only act as yourself.")

        # Which patients does this request touch?
        patients = _ints(
            params.get("patient_id"), params.get("pid"),
            request.query_params.get("patient_id"), body.get("patient_id"),
        )
        for key, model in OWNED_BY_PATIENT.items():
            if key in params:
                row = db.get(model, int(params[key])) if str(params[key]).isdigit() else None
                if row is None:
                    _deny(404, "Not found.")
                patients.add(row.patient_id)

        for pid in patients:
            if not can_see_patient(db, user, pid):
                _deny(403, "You don't have access to this person's records.")
        if request.method == "GET":
            for pid in patients:
                _log_view(db, user, pid, path)
    finally:
        db.close()


def current_user(request: Request) -> SimpleNamespace:
    """Use in a route to get the signed-in user (set by authorize)."""
    user = getattr(request.state, "user", None)
    if user is None:
        _deny(401, "Please sign in again — your session has ended.")
    return user
