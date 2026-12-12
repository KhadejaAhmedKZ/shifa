"""Analytics Agent — turns the patient's real data into plain-language insight."""
from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.ai.prompts import ANALYTICS_AGENT
from backend.services import checkin_service, patient_service


class AnalyticsAgent(BaseAgent):
    name = "analytics"
    system_prompt = ANALYTICS_AGENT
    temperature = 0.2

    def inspect(self, ctx: AgentContext) -> AgentResult:
        rows = patient_service.recent_symptoms(ctx.db, ctx.patient.id, limit=10)
        scores = [s.pain_level for s in rows if s.pain_level is not None]
        checkins = list(reversed(checkin_service.list_checkins(ctx.db, ctx.patient.id, limit=30)))
        alerts = [a.get("message_en") for a in checkin_service.analyse(checkins).get("alerts", [])
                  if a.get("concerning")] if checkins else []
        data = {"checkins": len(checkins), "wellness_alerts": alerts, "pain_samples": len(scores)}
        if len(scores) >= 6:
            before, recent = round(sum(scores[3:6])/3, 1), round(sum(scores[:3])/3, 1)
            data.update(previous_three_mean=before, latest_three_mean=recent)
            detail = f"Average pain · previous 3 logs {before}/10 → latest 3 logs {recent}/10"
        else:
            detail = "Fewer than 6 pain ratings to compare"
        return AgentResult(self.name, detail, data=data)
