"""Base classes shared by all specialist agents.

An agent receives an :class:`AgentContext` (the user message plus everything it
might need — the patient record, conversation history, and a DB session) and
returns an :class:`AgentResult` (its contribution to the final answer plus any
structured side-data or urgency flag).
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend.models import User


@dataclass
class AgentContext:
    message: str
    patient: User
    db: Session


@dataclass
class AgentResult:
    agent: str
    content: str
    urgent: bool = False
    data: dict | None = None


class BaseAgent:
    #: unique key used by the router (e.g. "clinical")
    name: str = "base"
    #: system prompt from ``backend.ai.prompts``
    system_prompt: str = ""
    def inspect(self, ctx: AgentContext) -> AgentResult:
        """Return observations only. The coordinator owns all decisions."""
        raise NotImplementedError
