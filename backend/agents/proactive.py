"""Proactive care agent: notices problems before anyone asks.

It runs by itself (every few hours in the background, and when the patient
opens the app). It reuses the rule-based ``care_signals`` scan, and turns each
worrying signal into a *pending* proposal the patient approves or declines,
exactly like the ones the care agent makes in chat. Nothing happens without
the patient's OK.

A signal is not proposed again while its card is waiting, nor for a week
after the patient decided on it, so the patient is never nagged.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.care_agent import care_signals, serialize_action
from backend.agents.visit_plan import recipients
from backend.models import AgentAction, User, UserRole
from backend.services import notification_service

logger = logging.getLogger("sanadi.proactive")

QUIET_DAYS = 7  # don't re-suggest a signal the patient already decided on
SCAN_EVERY = timedelta(hours=6)


def _next_weekday_morning(now: datetime) -> datetime:
    day = now + timedelta(days=2)
    while day.weekday() >= 5:  # Sat/Sun → Monday
        day += timedelta(days=1)
    return day.replace(hour=10, minute=0, second=0, microsecond=0)


def _plan(signal: dict, patient: User, now: datetime) -> dict | None:
    """Map one signal to the action the agent suggests (or None)."""
    key, text = signal["key"], signal["text"]
    lower = text[:1].lower() + text[1:]
    first = (patient.name or "your family member").split(" ")[0]
    if key == "missed_doses":
        return {
            "kind": "carer_alert",
            "summary": "Ask your family to help with your medicines",
            "why": f"I noticed {lower}. A gentle reminder from family can help.",
            "payload": {"message": f"{first} has missed some medicine doses this week ({text}). "
                                   "Could you check in and help with reminders?"},
        }
    if key == "pain_rising":
        return {
            "kind": "doctor_review",
            "summary": "Ask your doctor to look at your pain",
            "why": f"I noticed {lower}.",
            "payload": {"reason": f"Proactive check: {text}"},
        }
    if key.startswith("checkin_"):
        return {
            "kind": "doctor_review",
            "summary": "Ask your doctor about your check-in results",
            "why": f"Your camera check-ins changed: {text}",
            "payload": {"reason": f"Proactive check: {text}"},
        }
    if key == "labs":
        return {
            "kind": "doctor_review",
            "summary": "Ask your doctor to go over your lab results",
            "why": text,
            "payload": {"reason": f"Proactive check: {text}"},
        }
    if key == "no_followup":
        when = _next_weekday_morning(now)
        return {
            "kind": "appointment",
            "summary": f"Book a check-up visit on {when:%a %d %b} at 10:00",
            "why": f"{text}. A visit helps your care team keep an eye on things.",
            "payload": {"datetime": when.isoformat(), "department": "General", "reason": "Follow-up suggested by Sanadi"},
        }
    return None


def _recently_handled(db: Session, patient_id: int, key: str, now: datetime) -> bool:
    # payload is encrypted (item 18), so match after decrypting, not in SQL.
    marker = f'"signal": "{key}"'
    rows = [a for a in db.scalars(select(AgentAction).where(AgentAction.patient_id == patient_id)).all()
            if marker in (a.payload or "")]
    for a in rows:
        if a.status == "pending":
            return True
        if (a.decided_at or a.created_at) >= now - timedelta(days=QUIET_DAYS):
            return True
    return False


def scan_patient(db: Session, patient: User, now: datetime | None = None, notify: bool = True) -> list[AgentAction]:
    """Look at one patient's record and create new suggestions. Returns the new ones."""
    now = now or datetime.utcnow()
    found = care_signals(db, patient)
    created: list[AgentAction] = []
    for signal in found["signals"]:
        if signal.get("level") != "attention":
            continue
        plan = _plan(signal, patient, now)
        if not plan or _recently_handled(db, patient.id, signal["key"], now):
            continue
        payload = {**plan["payload"], "proactive": True, "signal": signal["key"], "icon": signal.get("icon", "")}
        if plan["kind"] == "carer_alert":
            allowed = recipients(db, patient.id, "medications")
            if not allowed:
                continue
            payload.update(scope="medications", recipient_ids=list(allowed), recipients=list(allowed.values()))
        action = AgentAction(
            patient_id=patient.id, kind=plan["kind"], payload=json.dumps(payload),
            summary=plan["summary"][:300], why=plan["why"][:400], status="pending", created_at=now,
        )
        db.add(action)
        created.append(action)
    if created:
        db.commit()
        if notify:
            notification_service.notify(
                db, patient.id, "Sanadi noticed something",
                f"{len(created)} suggestion(s) are waiting for your OK on your home page.",
            )
        logger.info("Proactive scan: %d new suggestion(s) for patient %s", len(created), patient.id)
    return created


def scan_all(db: Session) -> int:
    patients = db.scalars(select(User).where(User.role == UserRole.patient)).all()
    total = 0
    for p in patients:
        try:
            total += len(scan_patient(db, p))
        except Exception as exc:  # one bad record must not stop the others
            db.rollback()
            logger.warning("Proactive scan failed for patient %s: %s", p.id, exc)
    return total


async def run_forever(session_factory, every: timedelta = SCAN_EVERY) -> None:
    """Background loop started with the app."""
    def once() -> int:
        db = session_factory()  # opened in the worker thread that uses it
        try:
            return scan_all(db)
        finally:
            db.close()

    while True:
        try:
            n = await asyncio.to_thread(once)
            logger.info("Proactive scan done: %d new suggestion(s)", n)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Proactive scan skipped: %s", exc)
        await asyncio.sleep(every.total_seconds())


def proactive_feed(db: Session, patient_id: int) -> list[dict]:
    rows = [a for a in db.scalars(
        select(AgentAction).where(AgentAction.patient_id == patient_id, AgentAction.status == "pending")
        .order_by(AgentAction.created_at.desc())
    ).all() if '"proactive": true' in (a.payload or "")]
    return [serialize_action(a) for a in rows]
