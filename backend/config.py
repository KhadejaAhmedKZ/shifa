"""Application configuration loaded from environment / .env file."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    app_name: str = "Sanadi AI"
    debug: bool = True
    database_url: str = "sqlite:///./shifa.db"
    # Comma-separated list of allowed CORS origins, or "*" for any.
    allowed_origins: str = (
        "https://khadejaahmedkz.github.io,http://localhost:5183,http://localhost:5173,"
        "http://127.0.0.1:5183,http://127.0.0.1:5173"
    )
    # Seed demo patients automatically on startup if the DB is empty.
    seed_on_start: bool = True

    # Claude (Anthropic) — main model for text and reasoning
    anthropic_api_key: str = ""
    claude_model: str = "claude-opus-5-5"

    # Gemini (Google) — photo analysis, and backup for text
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    # Single-call mode collapses the whole multi-agent pipeline into ONE Gemini
    # request per message. Essential on the free tier (5 requests/min). Set to
    # false to use the full fan-out pipeline (needs a higher quota / paid tier).
    single_call_mode: bool = True

    # VitalLens (camera vitals). Kept server-side: the browser talks to our
    # /checkin/vitallens proxy, which adds the key. Empty = open-source fallback.
    vitallens_api_key: str = ""
    vitallens_api_base: str = "https://api.rouast.com/vitallens-v3"

    # Auth
    # Set JWT_SECRET in production. If it is missing or weak, a random secret is
    # generated at start-up (everyone simply signs in again after a restart).
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720
    # Doctors cannot self-register unless they know this code. Empty = doctor
    # sign-up is closed (demo doctor accounts still work).
    provider_invite_code: str = ""
    # Failed sign-ins before an account is paused, and for how long.
    login_max_failures: int = 5
    login_lock_minutes: int = 10


_WEAK_SECRETS = {"", "change_me", "changeme", "secret", "dev"}


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.jwt_secret in _WEAK_SECRETS or len(s.jwt_secret) < 32:
        import secrets

        s.jwt_secret = secrets.token_urlsafe(48)
    return s


settings = get_settings()
