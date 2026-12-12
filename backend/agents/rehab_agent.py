"""Rehabilitation Agent — VR physiotherapy guidance and progress awareness."""
from __future__ import annotations

from backend.services import rehab_service

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.ai.prompts import REHAB_AGENT


class RehabAgent(BaseAgent):
    name = "rehabilitation"
    system_prompt = REHAB_AGENT
    temperature = 0.4

    def inspect(self, ctx: AgentContext) -> AgentResult:
        data = rehab_service.progress(ctx.db, ctx.patient.id)
        rows = data["recent"]
        detail = (f"{data['total_sessions']} sessions · {rows[0]['exercise']} · {rows[0]['reps']} reps"
                  if rows else "No rehab sessions recorded")
        return AgentResult(self.name, detail, data=data)
