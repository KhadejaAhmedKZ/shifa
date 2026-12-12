"""Accessibility Agent — adapts tone and format to the patient's needs."""
from backend.agents.base import AgentResult, BaseAgent
from backend.ai.prompts import ACCESSIBILITY_AGENT


class AccessibilityAgent(BaseAgent):
    name = "accessibility"
    system_prompt = ACCESSIBILITY_AGENT

    def inspect(self, ctx):
        from backend.utils.language import current_lang
        pref = ctx.patient.accessibility_needs
        return AgentResult(self.name, pref or "Plain language", data={
            "language": current_lang.get(), "preferences": pref,
            "format": "One step per line. Keep language simple. Offer read-aloud if helpful."})
