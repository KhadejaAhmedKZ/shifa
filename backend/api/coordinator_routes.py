"""Coordinator shortcuts share the care agent's tools, permissions and receipts."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.api.agent_routes import AgentRun, ReviewRun, _start_review, _start_run, _stream, _do_run
from backend.database import SessionLocal, get_db

router = APIRouter(prefix="/coordinator", tags=["coordinator"])


class VisitRequest(ReviewRun):
    focus: Literal["overview", "medicines", "recovery"] = "overview"


async def _visit(agent, focus):
    agent.team.route("", visit=True)
    agent._thinking(True, False)
    _, failed = agent._call_tool("prepare_next_visit", {"focus": focus})
    if failed:
        raise HTTPException(503, "I couldn’t check your visit. Refresh your drafts and try again.")
    return {"agent": "record-tools", "team": agent.team.report(), "plan": agent.plan, "steps": agent.steps, "proposals": agent.proposals,
            "reply": "", "sources": [], "videos": [], "emergency": False}


@router.post("/visit")
async def visit(req: VisitRequest, request: Request, db: Session = Depends(get_db)):
    return await _visit(_start_review(req, request, db), req.focus)


@router.post("/visit/stream")
async def stream_visit(req: VisitRequest, request: Request):
    db = SessionLocal()
    try:
        agent = _start_review(req, request, db)
    except Exception:
        db.close()
        raise
    return _stream(agent, _visit(agent, req.focus), db)


@router.post("/run")
async def run(req: AgentRun, request: Request, db: Session = Depends(get_db)):
    # Old clients must never log free text as a symptom or message carers on failure.
    agent, message = _start_run(req, request, db)
    return await _do_run(agent, message, db)


@router.post("/confirm")
def legacy_confirm():
    raise HTTPException(410, "Refresh the page and confirm a specific pending draft.")
