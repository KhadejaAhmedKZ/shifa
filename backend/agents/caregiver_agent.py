"""Caregiver Assistant — supports a family member helping a patient."""
from backend.agents.base import BaseAgent
from backend.ai.prompts import CAREGIVER_AGENT


class CaregiverAgent(BaseAgent):
    name = "caregiver"
    system_prompt = CAREGIVER_AGENT
    temperature = 0.4

    def inspect(self, ctx):
        from backend.agents.base import AgentResult
        from backend.agents.visit_plan import recipients
        scopes = {k: len(recipients(ctx.db, ctx.patient.id, k))
                  for k in ("appointments", "medications", "symptoms", "safety")}
        permitted = [k for k, count in scopes.items() if count]
        return AgentResult(self.name, ("Family access · " + ", ".join(permitted))
                           if permitted else "No carer permissions on file", data={"allowed_counts": scopes})
