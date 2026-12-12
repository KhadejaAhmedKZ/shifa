"""Perform approved changes within the caller's transaction. Return receipts, not promises."""
from datetime import datetime, timedelta
import json

from sqlalchemy import select

from backend.agents.visit_plan import recipients
from backend.models import (
    Appointment, AppointmentStatus, Escalation, Notification, SymptomLog,
    User, UserRole, VisitBrief,
)
from backend.services import appointment_service


class Changed(Exception):
    """The patient's approved preview no longer matches what we can do."""

    def __init__(self, message, replan=False):
        super().__init__(message)
        self.replan = replan


def verify(db, model, key):
    row = db.get(model, key, populate_existing=True)
    if row is None:
        raise Changed("Could not verify the change. Nothing was saved.")
    return row


def execute_action(db, action, edited=None):
    p = json.loads(action.payload)
    pid = action.patient_id
    kind = action.kind
    if edited is not None:
        if kind != "visit_brief" or not edited.strip():
            raise Changed("Review your draft and try again.")
        p["text"] = edited.strip()
    if kind in ("visit_brief", "visit_reminder"):
        visits = appointment_service.list_appointments(db, pid, upcoming_only=True)
        visit = visits[0] if visits else None
        if (not visit or visit.id != p["appointment_id"] or visit.scheduled_for.isoformat() != p["scheduled_for"]
                or visit.department != p.get("department", visit.department)):
            raise Changed("Your next visit changed. Prepare a fresh plan.", replan=True)
    if kind == "visit_brief":
        if not db.scalar(select(User.id).where(User.role == UserRole.provider)):
            raise Changed("No provider is connected. The brief was not shared.")
        if db.get(VisitBrief, visit.id):
            raise Changed("This visit already has a brief. Refresh your plan.")
        db.add(VisitBrief(appointment_id=visit.id, action_id=action.id, text=p["text"]))
        db.flush()
        saved = verify(db, VisitBrief, visit.id)
        if saved.text != p["text"] or saved.action_id != action.id:
            raise Changed("Could not verify this brief.")
        result = "Added to the doctor’s appointment queue"
    elif kind == "appointment":
        when = datetime.fromisoformat(p["datetime"])
        existing = appointment_service.list_appointments(db, pid, upcoming_only=True)
        if when <= datetime.utcnow() or ("visit_focus" in p and existing) or any(
            abs(a.scheduled_for - when) < timedelta(minutes=30) for a in existing
        ):
            raise Changed("The time is no longer available. Check your visits.")
        row = Appointment(patient_id=pid, scheduled_for=when, department=p["department"], reason=p["reason"])
        db.add(row)
        db.flush()
        p["booking_id"] = verify(db, Appointment, row.id).id
        result = f"Booked in Sanadi · {row.department} · {when:%d %b %Y, %H:%M}"
    elif kind in ("carer_alert", "visit_reminder"):
        scope = "appointments" if kind == "visit_reminder" else p.get("scope", "safety")
        carers = recipients(db, pid, scope)
        if not carers or list(carers) != p.get("recipient_ids", list(carers)):
            raise Changed("Carer access changed or is missing. No message was sent.")
        patient = db.get(User, pid)
        notes = [Notification(recipient_id=cid, title=f"Message from {patient.name}", body=p["message"],
                              urgent=False) for cid in carers]
        db.add_all(notes)
        db.flush()
        p["notification_ids"] = [verify(db, Notification, n.id).id for n in notes]
        result = "Delivered in Sanadi · " + ", ".join(carers.values())
    elif kind == "doctor_review":
        providers = db.scalars(select(User).where(User.role == UserRole.provider)).all()
        if not providers:
            raise Changed("No provider is connected. No request was sent.")
        # Keep previous requests and their original authors intact.
        row = Escalation(patient_id=pid, raised_by=pid, reason=p["reason"])
        db.add(row)
        patient = db.get(User, pid)
        for provider in providers:
            db.add(Notification(recipient_id=provider.id, title=f"Review requested for {patient.name}",
                                body=p["reason"], urgent=True))
        db.flush()
        p["review_id"] = verify(db, Escalation, row.id).id
        result = "Added to the care team’s review queue"
    elif kind == "symptom_log":
        row = SymptomLog(patient_id=pid, description=p["description"], pain_level=p.get("pain_level"))
        db.add(row)
        db.flush()
        p["symptom_id"] = verify(db, SymptomLog, row.id).id
        result = "Saved to your record"
    else:
        raise Changed("Unknown action. Nothing was saved.")
    action.payload = json.dumps(p)
    return result


def tracking(db, action):
    """Re-read the destination so the patient can see later changes as well."""
    if action.status != "done":
        return None
    p = json.loads(action.payload)
    if action.kind == "visit_brief":
        row = db.get(VisitBrief, p["appointment_id"])
        appt = db.get(Appointment, p["appointment_id"])
        if not row or row.action_id != action.id or not appt or appt.patient_id != action.patient_id:
            return "unverified"
        if appt.status == AppointmentStatus.cancelled:
            return "cancelled"
        return "acknowledged" if row.seen_at else "shared"
    if "booking_id" in p:
        row = db.get(Appointment, p["booking_id"])
        return row.status.value if row and row.patient_id == action.patient_id else "unverified"
    if "review_id" in p:
        row = db.get(Escalation, p["review_id"])
        return row.status.value if row and row.patient_id == action.patient_id else "unverified"
    if "notification_ids" in p:
        rows = [db.get(Notification, i) for i in p["notification_ids"]]
        return "delivered" if rows and all(rows) else "unverified"
    if "symptom_id" in p:
        row = db.get(SymptomLog, p["symptom_id"])
        return "saved" if row and row.patient_id == action.patient_id else "unverified"
    return None
