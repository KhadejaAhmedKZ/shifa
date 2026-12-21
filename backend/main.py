"""Sanadi AI — FastAPI application entry point.

Run with:  uvicorn backend.main:app --reload
Docs at:   http://localhost:8000/docs
"""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from backend.utils.access import authorize

from backend.ai.llm import ai
from backend.api import (
    agent_routes,
    auth_routes,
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
    # Item 23: delete data that is past its retention period, once a day.
    from backend.services import retention

    cleaner = asyncio.create_task(retention.run_forever(SessionLocal))
    loader = asyncio.create_task(_load_ai_later())
    yield
    loader.cancel()
    scanner.cancel()
    cleaner.cancel()
    logger.info("Sanadi AI shutting down.")


async def _load_ai_later(delay: float = 15) -> None:
    """Load the AI libraries once the first visitors have been answered."""
    await asyncio.sleep(delay)
    await asyncio.to_thread(ai.preload)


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
        else:
            # Older databases: give the demo doctor their demo patients (item 11).
            from backend.seed import ensure_demo_care_team

            ensure_demo_care_team(db)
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

# CORS (item 27): exact sites from ALLOWED_ORIGINS, never "*"; only the
# methods and headers the app uses.
from backend.config import cors_origins  # noqa: E402

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(settings.allowed_origins),
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Sanadi-CSRF", "X-Lang"],
    max_age=600,
)

# Item 26: rate limit every route and cap request size.
from backend.utils.limits import LimitsMiddleware  # noqa: E402

app.add_middleware(LimitsMiddleware)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(self), microphone=(self), geolocation=()",
    "Cache-Control": "no-store",  # health data must not sit in shared caches
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    # Item 27: the API only returns data, so it may load and frame nothing.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "Cross-Origin-Resource-Policy": "same-site",
}


@app.middleware("http")
async def https_only(request, call_next):
    """Item 16: send plain-HTTP visitors to HTTPS. The host's proxy ends TLS and
    says which scheme the visitor used in X-Forwarded-Proto."""
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if proto == "http" and settings.force_https and not settings.is_development:
        url = request.url.replace(scheme="https", port=None)
        return RedirectResponse(str(url), status_code=308)
    return await call_next(request)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        if k == "Content-Security-Policy" and settings.debug and request.url.path in ("/docs", "/redoc"):
            continue  # the local API explorer loads its own scripts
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
    auth_routes,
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
