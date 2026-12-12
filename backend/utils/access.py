"""Who may call which endpoint, and whose records they may see.

Deny by default (item 12): every route must appear in RULES below, or the
request is refused, so a new route is blocked until someone gives it a rule.
A test walks every route and fails if one has no rule.

* public   — open to everyone (sign-in, health checks, public catalogues).
* self     — any signed-in user, acting only on their own account. Any patient
             named in the request is still checked.
* patient  — must name a patient (URL, query, form/JSON body, or a record id
             that leads to one) and the caller must be allowed to see them.
* owner    — only the patient themself (who may see and share their record).
* provider — doctors only.
* carer    — Primary Carers only, acting as themselves.
* vitals   — the VitalLens proxy: a sign-in token or a short scan pass cookie.

Who can see a patient:
* the patient themself;
* a doctor assigned to them, or with active emergency access (item 11);
* a carer they linked, and only for the categories they shared (item 14):
  CARER_SCOPES maps each route a carer may use to the category it needs.

Ids sent in the request (caregiver_id, provider_id, user_id) must be the
caller's own. When a carer or doctor opens a patient's record it is written
to the patient's access log (shown on their Privacy page).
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
    Medication,
    MedicationDelivery,
    User,
    UserRole,
)
from backend.ai import privacy
from backend.services import care_team, sessions
from backend.utils.security import decode_token

# Paths outside the API routes (docs pages) that stay open.
PUBLIC_EXACT = {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}

# Every API route, by its path template → rule (see module docstring).
RULES: dict[str, str] = {
    "/": "public", "/health": "public",
    "/patients/login": "public", "/patients/register": "public",
    # Before a full sign-in; each route checks its own step token (auth_routes).
    "/auth/password-reset/request": "public", "/auth/password-reset/confirm": "public",
    "/auth/mfa/verify": "public", "/auth/mfa/setup": "public", "/auth/mfa/enable": "public",
    # Use the HttpOnly refresh cookie instead of a bearer token (CSRF-checked).
    "/auth/refresh": "public", "/auth/logout": "public",
    "/checkin/config": "public", "/care-market/providers": "public", "/care/modules": "public",

    "/auth/logout-all": "self", "/auth/sessions": "self", "/auth/password/change": "self",
    "/auth/mfa/status": "self", "/auth/mfa/disable": "self", "/auth/mfa/recovery-codes": "self",
    "/agent/library": "self", "/rehab/exercises": "self", "/coordinator/confirm": "self",
    "/caregivers/join": "self", "/chat/assistant": "self", "/checkin/scan-pass": "self",
    "/auth/my-data": "self", "/auth/delete-account": "self",

    "/checkin/vitallens/resolve-model": "vitals", "/checkin/vitallens/stream": "vitals",
    "/checkin/vitallens/file": "vitals",

    "/patients/{patient_id}/carer-invites": "owner", "/patients/{patient_id}/carers": "owner",
    "/patients/{patient_id}/carers/{carer_id}": "owner", "/patients/{patient_id}/care-team": "owner",
    "/caregivers/link": "owner",

    "/providers/patients": "provider", "/providers/appointments/queue": "provider",
    "/providers/appointments/{appointment_id}/acknowledge": "provider",
    "/providers/escalations": "provider", "/providers/escalations/{escalation_id}/status": "provider",
    "/providers/patients/{patient_id}/summary": "provider",
    "/providers/patients/{patient_id}/case-insights": "provider",
    "/providers/break-glass": "provider", "/providers/break-glass/{access_id}/end": "provider",
    "/analytics/population": "provider", "/checkin/drift": "provider",

    "/caregivers/{caregiver_id}/patients": "carer", "/caregivers/{caregiver_id}/notifications": "carer",
    "/caregivers/{caregiver_id}/patients/{patient_id}/overview": "carer",
    "/caregivers/{caregiver_id}/patients/{patient_id}/education": "carer",
    "/caregivers/escalations": "carer",
}
for _t in (
    "/agent/actions/{action_id}/confirm", "/agent/actions/{action_id}/decline", "/agent/actions/{patient_id}",
    "/agent/memory/{memory_id}", "/agent/memory/{patient_id}", "/agent/proactive/{patient_id}",
    "/agent/review", "/agent/review/stream", "/agent/run", "/agent/run/stream",
    "/analytics/patients/{patient_id}", "/appointments", "/appointments/{appointment_id}",
    "/body/assessments", "/body/assessments/{assessment_id}/analyze", "/body/patients/{patient_id}/assessments",
    "/care-market/bookings", "/care-market/bookings/{booking_id}/cancel",
    "/care-market/bookings/{booking_id}/reschedule", "/care-market/deliveries",
    "/care-market/deliveries/{delivery_id}/advance", "/care-market/deliveries/{delivery_id}/cancel",
    "/care-market/patients/{patient_id}/bookings", "/care-market/patients/{patient_id}/deliveries",
    "/chat", "/chat/image", "/checkin", "/checkin/patients/{patient_id}",
    "/checkin/{checkin_id}/explain", "/checkin/{checkin_id}/movement",
    "/coordinator/run", "/coordinator/visit", "/coordinator/visit/stream",
    "/exercise/coach", "/exercise/patients/{patient_id}/sessions", "/exercise/sessions",
    "/labs", "/labs/patients/{patient_id}", "/labs/patients/{patient_id}/explain",
    "/meals", "/meals/image", "/meals/patients/{patient_id}",
    "/medications", "/medications/log",
    "/monitoring/events", "/monitoring/events/{event_id}/respond", "/monitoring/patients/{patient_id}/events",
    "/patients/symptoms", "/patients/{patient_id}", "/patients/{patient_id}/access-log",
    "/patients/{patient_id}/appointments", "/patients/{patient_id}/dashboard",
    "/patients/{patient_id}/medications",
    "/rehab/patients/{patient_id}/progress", "/rehab/sessions",
):
    RULES[_t] = "patient"

# Item 14: the only patient routes a carer may use, and the category the
# patient must have shared for each. "any" = any link (the route itself shows
# only shared categories). Every other patient route is closed to carers.
CARER_SCOPES: dict[str, str] = {
    "/caregivers/{caregiver_id}/patients/{patient_id}/overview": "any",
    "/caregivers/{caregiver_id}/patients/{patient_id}/education": "any",
    "/caregivers/escalations": "any",
    "/chat/assistant": "any",
    "/patients/{patient_id}/medications": "medications", "/medications": "medications",
    "/medications/log": "medications",
    "/care-market/patients/{patient_id}/deliveries": "medications", "/care-market/deliveries": "medications",
    "/care-market/deliveries/{delivery_id}/advance": "medications",
    "/care-market/deliveries/{delivery_id}/cancel": "medications",
    "/patients/{patient_id}/appointments": "appointments", "/appointments": "appointments",
    "/appointments/{appointment_id}": "appointments",
    "/care-market/patients/{patient_id}/bookings": "appointments", "/care-market/bookings": "appointments",
    "/care-market/bookings/{booking_id}/cancel": "appointments",
    "/care-market/bookings/{booking_id}/reschedule": "appointments",
    "/patients/symptoms": "symptoms", "/checkin/patients/{patient_id}": "symptoms",
    "/monitoring/patients/{patient_id}/events": "safety", "/monitoring/events": "safety",
    "/monitoring/events/{event_id}/respond": "safety",
}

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
# The same, for ids sent in the request body or form.
BODY_OWNED_BY_PATIENT = {"medication_id": Medication}

SCAN_COOKIE = "sanadi_scan"

LOG_EVERY = timedelta(minutes=10)


def _deny(status: int, detail: str):
    raise HTTPException(status_code=status, detail=detail)


def _ints(*values) -> set[int]:
    out = set()
    for v in values:
        try:
            if v is not None and str(v).strip() != "":
                out.add(int(v))
        except (TypeError, ValueError):
            pass
    return out


def carer_scopes(db, carer_id: int, patient_id: int) -> set[str] | None:
    """The categories this patient shared with this carer (None = not linked)."""
    scopes = db.scalar(select(CareLink.scopes).where(
        CareLink.caregiver_id == carer_id, CareLink.patient_id == patient_id))
    return None if scopes is None else {x.strip() for x in scopes.split(",") if x.strip()}


def can_see_patient(db, user: User, patient_id: int, need: str = "any") -> bool:
    """need: for carers, the category the request touches ("any" = any link)."""
    if user.role == UserRole.provider:
        return care_team.provider_can_see(db, user.id, patient_id)
    if user.role == UserRole.patient:
        return user.id == patient_id
    scopes = carer_scopes(db, user.id, patient_id)
    return scopes is not None and (need == "any" or need in scopes)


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
    if user.role == UserRole.provider and not care_team.is_assigned(db, user.id, patient_id):
        area = f"emergency access · {area}"
    db.add(AccessLog(patient_id=patient_id, viewer_id=user.id, viewer_role=user.role.value, what=area[:120]))
    from backend.services import audit

    audit.record(db, "record.view", actor_id=user.id, subject_id=patient_id,
                 detail=f"{user.role.value} {request_template(path)}")
    db.commit()


async def _read_body(request: Request) -> dict:
    """JSON or form fields of the request (cached, so the route can still read them)."""
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return {}
    kind = request.headers.get("content-type", "")
    try:
        if "json" in kind:
            raw = await request.body()
            parsed = json.loads(raw) if raw else {}
            return parsed if isinstance(parsed, dict) else {}
        if "multipart/form-data" in kind or "x-www-form-urlencoded" in kind:
            form = await request.form()
            return {k: v for k, v in form.items() if isinstance(v, str)}
    except ValueError:
        pass
    return {}


def _scan_pass_user(db, request: Request):
    """The user behind a VitalLens scan pass cookie, if it is valid."""
    raw = request.cookies.get(SCAN_COOKIE)
    claims = decode_token(raw, purpose="vitals") if raw else None
    if not claims:
        return None
    found = sessions.resolve_session(db, claims.get("sid"), int(claims["sub"]))
    return found


async def authorize(request: Request) -> None:
    """App-wide dependency: authenticate, then check access to every id."""
    if request.method == "OPTIONS":
        return
    path = request.url.path
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    if template is None:
        if path in PUBLIC_EXACT or path.startswith("/docs/"):
            return
        _deny(404, "Not found.")
    rule = RULES.get(template)
    if rule is None:
        # Deny by default: a route nobody has given a rule to stays closed.
        _deny(403, "This endpoint has no access rule yet.")
    if rule == "public":
        return

    db = SessionLocal()
    try:
        user = None
        token = sessions.bearer(request)
        if token:
            # Checks signature, pinned algorithm, exp/iat/sub/jti, and that the
            # session (device) has not been signed out.
            found = sessions.resolve(db, token)
            if found:
                user, claims = found
                request.state.session_id = claims["sid"]
        if user is None and rule == "vitals":
            user = _scan_pass_user(db, request)
        if user is None:
            _deny(401, "Please sign in again — your session has ended.")
        # A plain snapshot: the DB session closes before the route runs.
        request.state.user = SimpleNamespace(id=user.id, role=user.role, name=user.name, email=user.email)

        if rule == "provider" and user.role != UserRole.provider:
            _deny(403, "This area is for doctors only.")
        if rule == "carer" and user.role != UserRole.caregiver:
            _deny(403, "This area is for Primary Carers.")

        params = dict(request.path_params)
        body = await _read_body(request)

        # Acting as someone else?
        for cid in _ints(params.get("caregiver_id"), body.get("caregiver_id")):
            if user.role == UserRole.caregiver and cid != user.id:
                _deny(403, "You can only act as yourself.")
        for pid in _ints(body.get("provider_id")):
            if user.role != UserRole.provider or pid != user.id:
                _deny(403, "You can only act as yourself.")
        for uid in _ints(body.get("user_id")):
            if uid != user.id:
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
        for key, model in BODY_OWNED_BY_PATIENT.items():
            for rid in _ints(body.get(key)):
                row = db.get(model, rid)
                if row is None:
                    _deny(404, "Not found.")
                patients.add(row.patient_id)

        if rule == "patient" and not patients:
            _deny(400, "Say which person this is for (patient_id).")
        if rule == "owner" and any(pid != user.id for pid in patients):
            _deny(403, "Only the patient can do this.")

        need = "any"
        if user.role == UserRole.caregiver and patients:
            need = CARER_SCOPES.get(template)
            if need is None:
                _deny(403, "Your carer access doesn't include this.")
        for pid in patients:
            if not can_see_patient(db, user, pid, need):
                if user.role == UserRole.caregiver and carer_scopes(db, user.id, pid) is not None:
                    _deny(403, f"They haven't shared their {need} with you.")
                _deny(403, "You don't have access to this person's records.")
        if request.method == "GET":
            for pid in patients:
                _log_view(db, user, pid, path)
        # Item 20: these are the names AI prompts in this request may mention.
        privacy.set_scope(user.id, patients)
    finally:
        db.close()


def current_user(request: Request) -> SimpleNamespace:
    """Use in a route to get the signed-in user (set by authorize)."""
    user = getattr(request.state, "user", None)
    if user is None:
        _deny(401, "Please sign in again — your session has ended.")
    return user


def request_template(path: str) -> str:
    """Route shape only (numbers removed), so no record content reaches the log."""
    return re.sub(r"/\d+", "/{id}", path)[:120]
