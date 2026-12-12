"""Medication reconciliation from active prescriptions and logged doses only."""
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import select

from backend.agents.base import AgentResult, BaseAgent
from backend.ai import knowledge
from backend.models import MedicationLog
from backend.services import medication_service


class MedicationAgent(BaseAgent):
    name = "medication"
    system_prompt = ("Review adherence and missing information. Never recommend changing doses. "
                     "Unmatched medicines need a pharmacist, not inferred interaction advice.")

    def inspect(self, ctx):
        meds = medication_service.list_medications(ctx.db, ctx.patient.id)
        names = {m.id: m.name for m in meds}
        now = datetime.utcnow()
        logs = ctx.db.scalars(select(MedicationLog).where(
            MedicationLog.medication_id.in_(names),
            MedicationLog.scheduled_for.between(now - timedelta(days=14), now)
        ).order_by(MedicationLog.scheduled_for.desc())).all()
        recent = [l for l in logs if l.scheduled_for >= now - timedelta(days=7)]
        prior = logs[len(recent):]
        missed = [l for l in recent if not l.taken]
        counts = Counter(names[l.medication_id] for l in missed)
        uncovered = [m.name for m in meds if not knowledge.for_medicine(m.name)]
        data = {
            "medicines": [{"name": m.name, "dosage": m.dosage, "schedule": m.schedule} for m in meds],
            "logged_last_week": len(recent), "missed_last_week": len(missed),
            "missed_previous_week": sum(not l.taken for l in prior) if prior else None,
            "logged_previous_week": len(prior), "missed_by_medicine": dict(counts),
            "adherence_percent": round(100 * (1 - len(missed) / len(recent))) if recent else None,
            "recent_missed_doses": [{"medicine": names[l.medication_id],
                                     "scheduled_for": l.scheduled_for.isoformat(timespec="minutes")}
                                    for l in missed[:10]],
            "without_library_page": uncovered,
        }
        detail = (f"{len(missed)} missed out of {len(recent)} logged doses in 7 days"
                  if recent else "No dose logs in the last 7 days")
        if prior:
            detail += f" · Previous 7 days: {data['missed_previous_week']} missed out of {len(prior)}"
        if uncovered:
            detail += " · No library page for " + ", ".join(uncovered)
        return AgentResult(self.name, detail, data=data)
