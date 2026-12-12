"""Who is on a patient's care team (item 11 of the security plan).

* A doctor sees only patients assigned to them (CareAssignment).
* In an emergency a doctor may open "break-glass" access to another patient:
  it needs a written reason, ends after BREAK_GLASS_HOURS, is written to the
  patient's access log and sends the patient a notice.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import or_, select, update

from backend.config import settings
from backend.models import AccessLog, BreakGlassAccess, CareAssignment, User, UserRole

REASON_MIN, REASON_MAX = 20, 500


def is_assigned(db, provider_id: int, patient_id: int) -> bool:
    return db.scalar(select(CareAssignment.id).where(
        CareAssignment.provider_id == provider_id, CareAssignment.patient_id == patient_id)) is not None


def active_break_glass(db, provider_id: int, patient_id: int) -> BreakGlassAccess | None:
    now = datetime.utcnow()
    return db.scalar(select(BreakGlassAccess).where(
        BreakGlassAccess.provider_id == provider_id, BreakGlassAccess.patient_id == patient_id,
        BreakGlassAccess.ended_at.is_(None), BreakGlassAccess.expires_at > now,
    ).order_by(BreakGlassAccess.expires_at.desc()))


def provider_can_see(db, provider_id: int, patient_id: int) -> bool:
    return is_assigned(db, provider_id, patient_id) or active_break_glass(db, provider_id, patient_id) is not None


def visible_patient_ids(db, provider_id: int) -> set[int]:
    """Assigned patients plus patients under active emergency access."""
    now = datetime.utcnow()
    assigned = db.scalars(select(CareAssignment.patient_id).where(CareAssignment.provider_id == provider_id))
    emergency = db.scalars(select(BreakGlassAccess.patient_id).where(
        BreakGlassAccess.provider_id == provider_id, BreakGlassAccess.ended_at.is_(None),
        BreakGlassAccess.expires_at > now))
    return set(assigned) | set(emergency)


def visible_patients(db, user) -> list[User]:
    """The patients a doctor's lists (roster, queue, alerts) may include."""
    ids = visible_patient_ids(db, user.id)
    if not ids:
        return []
    return db.scalars(select(User).where(User.role == UserRole.patient, User.id.in_(ids))).all()


def assign(db, provider_id: int, patient_id: int, created_by: str = "admin") -> CareAssignment:
    row = db.scalar(select(CareAssignment).where(
        CareAssignment.provider_id == provider_id, CareAssignment.patient_id == patient_id))
    if row is None:
        row = CareAssignment(provider_id=provider_id, patient_id=patient_id, created_by=created_by)
        db.add(row)
        db.commit()
    return row


def unassign(db, provider_id: int, patient_id: int) -> None:
    row = db.scalar(select(CareAssignment).where(
        CareAssignment.provider_id == provider_id, CareAssignment.patient_id == patient_id))
    if row is not None:
        db.delete(row)
        db.commit()


def open_break_glass(db, provider, patient: User, reason: str) -> BreakGlassAccess:
    from backend.services.auth_security import notify

    now = datetime.utcnow()
    row = BreakGlassAccess(provider_id=provider.id, patient_id=patient.id, reason=reason,
                           opened_at=now, expires_at=now + timedelta(hours=settings.break_glass_hours))
    db.add(row)
    # Always logged (not throttled like ordinary record views).
    db.add(AccessLog(patient_id=patient.id, viewer_id=provider.id, viewer_role="provider",
                     what="emergency access opened"))
    from backend.services import audit

    audit.record(db, "breakglass.opened", actor_id=provider.id, subject_id=patient.id)
    notify(db, patient.id, "Emergency access to your record",
           f"{provider.name} opened emergency access to your health record until "
           f"{row.expires_at:%d %b %Y, %H:%M} UTC. Reason given: {reason} "
           "You can see this on your Privacy page. If you did not expect it, contact your clinic.")
    db.commit()
    db.refresh(row)
    return row


def end_break_glass(db, provider_id: int, access_id: int) -> bool:
    res = db.execute(update(BreakGlassAccess).where(
        BreakGlassAccess.id == access_id, BreakGlassAccess.provider_id == provider_id,
        BreakGlassAccess.ended_at.is_(None)).values(ended_at=datetime.utcnow()))
    if res.rowcount:
        from backend.services import audit

        audit.record(db, "breakglass.ended", actor_id=provider_id, detail=f"access={access_id}")
    db.commit()
    return res.rowcount > 0


def serialize_access(row: BreakGlassAccess, names: dict[int, str]) -> dict:
    now = datetime.utcnow()
    return {
        "id": row.id,
        "patient_id": row.patient_id,
        "patient_name": names.get(row.patient_id, ""),
        "provider_name": names.get(row.provider_id, ""),
        "reason": row.reason,
        "opened_at": row.opened_at.isoformat() + "Z",
        "expires_at": row.expires_at.isoformat() + "Z",
        "active": row.ended_at is None and row.expires_at > now,
    }


def care_team(db, patient_id: int) -> dict:
    """What the patient sees: their doctors and every emergency access."""
    doctors = db.execute(select(User, CareAssignment).join(CareAssignment, CareAssignment.provider_id == User.id)
                         .where(CareAssignment.patient_id == patient_id)).all()
    rows = db.scalars(select(BreakGlassAccess).where(BreakGlassAccess.patient_id == patient_id)
                      .order_by(BreakGlassAccess.opened_at.desc()).limit(20)).all()
    names = {u.id: u.name for u in db.scalars(select(User).where(
        or_(User.id.in_([r.provider_id for r in rows]), User.id == patient_id)))}
    return {
        "doctors": [{"id": u.id, "name": u.name, "since": a.created_at.isoformat() + "Z"} for u, a in doctors],
        "emergency_access": [serialize_access(r, names) for r in rows],
        "emergency_hours": settings.break_glass_hours,
    }
