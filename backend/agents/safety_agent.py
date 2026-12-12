"""Safety Agent — pre-screens every message and can halt the normal workflow."""
from __future__ import annotations

import re

from backend.agents.base import AgentResult, BaseAgent
from backend.ai.prompts import SAFETY_AGENT


class SafetyAgent(BaseAgent):
    name = "safety"
    system_prompt = SAFETY_AGENT
    temperature = 0.0

    def inspect(self, ctx):
        urgent = _looks_critical(ctx.message)
        return AgentResult(self.name, "Urgent language detected" if urgent else "Emergency phrase check complete",
                           urgent=urgent, data={"urgent_phrase": urgent})


_CRITICAL_KEYWORDS = (
    "chest pain",
    "chest tightness",
    "crushing chest",
    "heart attack",
    "can't breathe",
    "cannot breathe",
    "difficulty breathing",
    "trouble breathing",
    "gasping",
    "not breathing",
    "choking",
    "suicidal",
    "kill myself",
    "want to die",
    "end my life",
    "hurt myself",
    "unconscious",
    "passed out",
    "fainted",
    "collapsed",
    "seizure",
    "severe bleeding",
    "vomiting blood",
    "coughing blood",
    "stroke",
    "face drooping",
    "slurred speech",
    "numb on one side",
    "can't feel my",
    "worst headache",
    "overdose",
    "anaphylaxis",
    "allergic reaction",
    "call an ambulance",
    "call 911",
    "call 999",
    "call 112", "call 998", "ألم في صدري", "ألم في الصدر", "الم في صدري", "ما اقدر اتنفس",
    "لا أستطيع التنفس", "سینے میں درد", "سانس نہیں آ رہی",
)


def _looks_critical(message: str) -> bool:
    low = message.lower().strip().replace("’", "'")
    # A short educational topic alone is not an incident report.
    if re.fullmatch(
        r"(?:(?:what (?:is|are)|explain|define) )?(?:the )?(?:(?:warning )?(?:signs|symptoms) of )?"
        r"(?:(?:a|an) )?(?:serious )?(?:stroke|heart attack|seizure|allergic reaction)(?: signs| symptoms)?[?.]?", low
    ) and low.startswith(("what ", "explain ", "define ", "stroke signs", "stroke symptoms")):
        return False
    return any(k in low for k in _CRITICAL_KEYWORDS)
