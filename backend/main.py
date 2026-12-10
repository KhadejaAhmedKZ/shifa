"""Sanadi AI — FastAPI application entry point.

Run with:  uvicorn backend.main:app --reload
Docs at:   http://localhost:8000/docs
"""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware

from backend.utils.access import authorize

from backend.ai.llm import ai
from backend.api import (
    agent_routes,
    body_routes,
    care_market_routes,
    checkin_routes,
    exercise_routes,
    coordinator_routes,
    meal_routes,
    monitoring_routes,
    lab_routes,
    analytics_routes,
    appointment_routes,
    care_routes,
    caregiver_routes,
    chat_routes,
    doctor_routes,
    patient_routes,
    rehab_routes,
)
from backend.config import settings
from backend.database import init_db
from backend.utils import language
from backend.utils.logger import configure_logging, get_logger

logger = get_logger("sanadi.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    init_db()
    if settings.seed_on_start:
        _maybe_seed()
    logger.info(
        "Sanadi AI starting — AI providers: %s",
        ai.status(),
    )
    # Proactive agent: scans every patient every few hours and drafts suggestions.
    from backend.agents import proactive
    from backend.database import SessionLocal

    scanner = asyncio.create_task(proactive.run_forever(SessionLocal))
    yield
    scanner.cancel()
    logger.info("Sanadi AI shutting down.")


def _maybe_seed() -> None:
    """Seed demo data if there are no users yet (safe on fresh hosts)."""
    from backend.database import SessionLocal
    from backend.models import User

    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            from backend.seed import seed

            seed()
            logger.info("Seeded demo data on startup.")
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Startup seed skipped: %s", exc)
    finally:
        db.close()


app = FastAPI(
    title=settings.app_name,
    description="An intelligent multi-agent healthcare companion.",
    version="0.1.0",
    lifespan=lifespan,
    # Every route requires sign-in and is checked for who may see whose data.
    dependencies=[Depends(authorize)],
    # API explorer only while developing.
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
    openapi_url="/openapi.json" if settings.debug else None,
)

# CORS — configurable via ALLOWED_ORIGINS ("*" or comma-separated list).
_origins = (
    ["*"]
    if settings.allowed_origins.strip() == "*"
    else [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(self), microphone=(self), geolocation=()",
    "Cache-Control": "no-store",  # health data must not sit in shared caches
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    return response


@app.middleware("http")
async def language_middleware(request, call_next):
    """Remember the UI language for this request (used to localise AI replies)."""
    token = language.current_lang.set(language.normalise(request.headers.get("x-lang")))
    try:
        return await call_next(request)
    finally:
        language.current_lang.reset(token)


for module in (
    agent_routes,
    chat_routes,
    coordinator_routes,
    care_market_routes,
    patient_routes,
    caregiver_routes,
    doctor_routes,
    appointment_routes,
    analytics_routes,
    rehab_routes,
    care_routes,
    lab_routes,
    body_routes,
    meal_routes,
    monitoring_routes,
    checkin_routes,
    exercise_routes,
):
    app.include_router(module.router)


@app.get("/", tags=["meta"])
def root():
    return {
        "app": settings.app_name,
        "tagline": "Your AI-powered healthcare support, always by your side.",
        "ai": ai.status(),
        "docs": "/docs",
    }


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok", "ai_online": ai.online, **ai.status()}
