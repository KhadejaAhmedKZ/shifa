"""Read patient notes. Symptom logging is a draft, never an implicit side effect."""
from backend.agents.base import AgentResult, BaseAgent
from backend.ai.prompts import ENGAGEMENT_AGENT
from backend.services import patient_service


class EngagementAgent(BaseAgent):
    name = "engagement"
    system_prompt = ENGAGEMENT_AGENT

    def inspect(self, ctx):
        rows = patient_service.recent_symptoms(ctx.db, ctx.patient.id, limit=10)
        notes = [{"when": s.logged_at.isoformat(timespec="minutes"), "description": s.description,
                  "pain": s.pain_level} for s in rows]
        scores = [n["pain"] for n in notes if n["pain"] is not None]
        detail = f"{len(notes)} recent symptom notes"
        if scores:
            detail += f" · Last recorded pain {scores[0]}/10"
        return AgentResult(self.name, detail, data={"notes": notes, "ratings": scores})
