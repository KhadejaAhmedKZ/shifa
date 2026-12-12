"""Scheduling reads. Only the shared approval handler can write a visit."""
from backend.agents.base import BaseAgent, AgentResult
from backend.ai.prompts import OPERATIONS_AGENT
from backend.services import appointment_service


class OperationsAgent(BaseAgent):
    name = "operations"
    system_prompt = OPERATIONS_AGENT

    def inspect(self, ctx):
        rows = appointment_service.list_appointments(ctx.db, ctx.patient.id, upcoming_only=True)
        visits = [{"department": a.department, "when": a.scheduled_for.isoformat(timespec="minutes"),
                   "reason": a.reason, "video": a.is_video} for a in rows[:10]]
        detail = f"Next visit · {rows[0].department} · {rows[0].scheduled_for:%d %b, %H:%M}" if rows else "No upcoming visits"
        return AgentResult(self.name, detail, data={"visits": visits, "count": len(rows)})
