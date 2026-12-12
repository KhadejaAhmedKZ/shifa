"""How long each kind of data is kept, and the job that deletes what has expired
(security plan item 23).

| Data                                   | Kept for                         |
|----------------------------------------|----------------------------------|
| Care-assistant chat history            | 90 days                          |
| Notifications                          | 90 days                          |
| Camera check-in readings               | 2 years                          |
| Decided agent steps (approved/declined)| 1 year after the decision        |
| Record-view log, emergency access      | 6 years (audit)                  |
| Ended sign-in sessions, invites        | 30 days after they end           |
| Password-reset links, sign-in lockouts | 1 day after they expire          |
| Clinical record (medicines, visits,    | While the account is open;       |
|  labs, symptoms, assessments...)       |  deleted with the account        |

Run by hand with ``python -m backend.services.retention`` (a dry run that only
counts) or ``... --apply``.
"""
from __future__ import annotations

import asyncio
import logging
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select

from backend.config import settings
from backend.models import (
    AccessLog, AgentAction, BreakGlassAccess, CareInvite, CheckIn, LoginThrottle,
    Message, Notification, PasswordReset, UserSession, VisitBrief,
)

logger = logging.getLogger("sanadi.retention")
RUN_EVERY = timedelta(hours=24)


@dataclass
class Rule:
    name: str
    model: type
    days: int
    expired: callable  # cutoff -> SQL condition


def rules() -> list[Rule]:
    s = settings
    return [
        Rule("chat history", Message, s.retention_chat_days, lambda c: Message.created_at < c),
        Rule("notifications", Notification, s.retention_notification_days, lambda c: Notification.created_at < c),
        Rule("check-in readings", CheckIn, s.retention_readings_days, lambda c: CheckIn.created_at < c),
        Rule("decided agent steps", AgentAction, s.retention_agent_steps_days, lambda c: and_(
            AgentAction.decided_at.is_not(None), AgentAction.decided_at < c,
            AgentAction.id.not_in(select(VisitBrief.action_id).where(VisitBrief.action_id.is_not(None))))),
        Rule("record-view log", AccessLog, s.retention_audit_days, lambda c: AccessLog.at < c),
        Rule("emergency access", BreakGlassAccess, s.retention_audit_days, lambda c: BreakGlassAccess.expires_at < c),
        Rule("ended sign-in sessions", UserSession, s.retention_signin_days, lambda c: or_(
            UserSession.expires_at < c, UserSession.revoked_at < c)),
        Rule("carer invites", CareInvite, s.retention_signin_days, lambda c: CareInvite.expires_at < c),
        Rule("password-reset links", PasswordReset, 1, lambda c: PasswordReset.expires_at < c),
        Rule("sign-in lockouts", LoginThrottle, 1, lambda c: and_(
            LoginThrottle.last_failure < c,
            or_(LoginThrottle.locked_until.is_(None), LoginThrottle.locked_until < datetime.utcnow()))),
    ]


def sweep(db, apply: bool = False, now: datetime | None = None) -> dict[str, int]:
    """Count (dry run) or delete everything past its retention period."""
    now = now or datetime.utcnow()
    out = {}
    for rule in rules():
        cond = rule.expired(now - timedelta(days=rule.days))
        if apply:
            out[rule.name] = db.execute(delete(rule.model).where(cond)).rowcount or 0
        else:
            out[rule.name] = db.scalar(select(func.count()).select_from(rule.model).where(cond)) or 0
    if apply:
        db.commit()
    return out


async def run_forever(session_factory, every: timedelta = RUN_EVERY) -> None:
    """Daily cleanup started with the app."""
    def once():
        db = session_factory()
        try:
            return sweep(db, apply=True)
        finally:
            db.close()

    while True:
        if settings.retention_enabled:
            try:
                removed = await asyncio.to_thread(once)
                logger.info("Retention cleanup: %s", {k: v for k, v in removed.items() if v} or "nothing expired")
            except Exception as exc:  # pragma: no cover - never stop the app
                logger.warning("Retention cleanup skipped: %s", exc.__class__.__name__)
        await asyncio.sleep(every.total_seconds())


if __name__ == "__main__":  # python -m backend.services.retention [--apply]
    from backend.database import SessionLocal

    session = SessionLocal()
    apply = "--apply" in sys.argv
    for name, n in sweep(session, apply=apply).items():
        print(f"{'deleted' if apply else 'would delete'} {n:6d}  {name}")
    session.close()
