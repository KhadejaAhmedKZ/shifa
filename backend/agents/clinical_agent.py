"""Clinical Agent — medical knowledge and education."""
from backend.agents.base import BaseAgent
from backend.ai.prompts import CLINICAL_AGENT


class ClinicalAgent(BaseAgent):
    name = "clinical"
    system_prompt = CLINICAL_AGENT
    temperature = 0.3

    def inspect(self, ctx):
        from sqlalchemy import select
        from backend.models import LabResult
        from backend.agents.base import AgentResult
        rows = ctx.db.scalars(select(LabResult).where(LabResult.patient_id == ctx.patient.id)
                              .order_by(LabResult.taken_at.desc()).limit(15)).all()
        labs = [{"test": r.test_name, "value": r.value, "unit": r.unit, "range": r.reference_range,
                 "status": r.status, "date": r.taken_at.date().isoformat()} for r in rows]
        latest = {}
        for r in labs:
            latest.setdefault(r["test"], r["status"])
        flags = [key for key, status in latest.items() if status != "normal"]
        detail = ("Flagged on latest results · " + ", ".join(flags)) if flags else (
            f"{len(latest)} tests · no latest flags" if labs else "No lab results on file")
        return AgentResult(self.name, detail, data={"labs": labs, "flagged": flags})
