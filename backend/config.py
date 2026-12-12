"""Application configuration loaded from environment / .env file."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App. Anything other than ENV=development is treated as production:
    # the server then refuses to start without strong secrets.
    env: str = "production"
    app_name: str = "Sanadi AI"
    debug: bool = True
    database_url: str = "sqlite:///./shifa.db"
    # Comma-separated list of exact allowed CORS origins ("*" is refused).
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
    # Legacy flag name. True keeps specialist checks local. False also asks
    # up to four specialists for model-assisted read-tool suggestions.
    # The core tool-use loop may make multiple provider calls in either mode.
    single_call_mode: bool = True

    # VitalLens (camera vitals). Kept server-side: the browser talks to our
    # /checkin/vitallens proxy, which adds the key. Empty = open-source fallback.
    vitallens_api_key: str = ""
    vitallens_api_base: str = "https://api.rouast.com/vitallens-v3"

    # Auth
    # JWT_SECRET is required (32+ characters) unless ENV=development, where a
    # random one is generated at start-up (everyone signs in again after a restart).
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    # Access tokens: 15 minutes (capped at 30 whatever this says). A refresh
    # token in an HttpOnly cookie gets a new one, and rotates every time.
    jwt_expire_minutes: int = 15
    refresh_days: int = 7          # a device must sign in again after this
    refresh_idle_hours: int = 12   # ...or after this long unused
    # Secure cookies need HTTPS; browsers treat http://localhost as secure too.
    cookie_secure: bool = True
    # Item 11: emergency access to a patient outside the doctor's care team.
    break_glass_hours: int = 4
    # Item 15: the VitalLens proxy (signed-in only, rate-limited, size-capped).
    vitals_requests_per_minute: int = 120
    vitals_max_upload_mb: int = 16
    # Item 26: requests per minute per person (or network address) on every route.
    rate_limits_enabled: bool = True
    rate_limit_per_minute: int = 60
    # Item 23: how long each kind of data is kept (days). The cleanup job runs
    # daily; set RETENTION_ENABLED=false to pause it.
    retention_enabled: bool = True
    retention_chat_days: int = 90
    retention_notification_days: int = 90
    retention_readings_days: int = 730
    retention_agent_steps_days: int = 365
    retention_audit_days: int = 2190
    retention_signin_days: int = 30
    # Doctors cannot self-register unless they know this code. Empty = doctor
    # sign-up is closed (demo doctor accounts still work).
    provider_invite_code: str = ""
    # Passwords (NIST SP 800-63B): length only, no forced symbols or digits.
    # 15 because multi-factor stays optional for older adults (single-factor).
    password_min_length: int = 15
    password_max_length: int = 128
    # Reject passwords seen in breaches (Have I Been Pwned range API: only the
    # first 5 characters of the SHA-1 hash leave the server).
    breach_check: bool = True
    # Sign-in lockout, stored in the database. After login_max_failures wrong
    # tries the pause grows 1, 2, 5, 10, then 30 minutes. A network (IP) gets
    # more room because people share one at home or in a clinic.
    login_max_failures: int = 5
    login_ip_max_failures: int = 30
    login_lock_steps: str = "1,2,5,10,30"
    # Proxies in front of the app that append to X-Forwarded-For (Render: 1).
    # 0 = use the direct peer address.
    trusted_proxy_hops: int = 0
    # Password reset links last this long and work once.
    reset_token_minutes: int = 15
    # Roles that must use an authenticator app (comma-separated: provider,caregiver).
    # Empty keeps it optional for everyone (demo accounts sign in with one tap).
    mfa_required_roles: str = ""
    # Secrets that must be present in production, comma-separated env names.
    # VitalLens is optional by design (the camera falls back to on-device).
    required_secrets: str = "JWT_SECRET,ANTHROPIC_API_KEY,GEMINI_API_KEY,DATA_KEYS"
    # Item 18: field-encryption keys, "id:secret,id:older-secret" (first = active).
    data_keys: str = ""
    # Item 16: redirect plain-HTTP requests (seen via the proxy) to HTTPS.
    force_https: bool = True

    @property
    def is_development(self) -> bool:
        return self.env.strip().lower() == "development"


MIN_SECRET_LENGTH = 32
# Pinned: HMAC only, so a token can never pick "none" or a public-key algorithm.
ALLOWED_JWT_ALGORITHMS = {"HS256", "HS384", "HS512"}
_WEAK_SECRETS = {"", "change_me", "changeme", "secret", "dev"}
_SECRET_FIELDS = ("jwt_secret", "anthropic_api_key", "gemini_api_key", "vitallens_api_key")


class MissingSecretError(RuntimeError):
    """Raised at start-up when production is missing a strong secret."""


def _weak(value: str) -> bool:
    v = value.strip()
    return v.lower() in _WEAK_SECRETS or v.lower().startswith(("your", "change")) or len(v) < MIN_SECRET_LENGTH


def _data_key_problems(raw: str, required: bool) -> list[str]:
    from backend.utils.crypto import parse_keys

    if not raw.strip():
        return ["DATA_KEYS is missing"] if required else []
    try:
        keys = parse_keys(raw)
    except ValueError as exc:
        return [str(exc)]
    return [f"DATA_KEYS key '{kid}' is too short or a placeholder (needs {MIN_SECRET_LENGTH}+ characters)"
            for kid, secret in keys if _weak(secret) or "development-only" in secret]


# Item 16: a remote database must be reached over TLS.
_TLS_OK = {"require", "verify-ca", "verify-full"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


def secure_database_url(url: str) -> str:
    """Add sslmode=require to a remote PostgreSQL URL that does not set it."""
    from sqlalchemy.engine import make_url

    if not url.startswith("postgres"):
        return url
    u = make_url(url.replace("postgres://", "postgresql://", 1))
    if (u.host or "") in _LOCAL_HOSTS or "sslmode" in u.query:
        return u.render_as_string(hide_password=False)
    return u.update_query_dict({"sslmode": "require"}).render_as_string(hide_password=False)


def database_tls_problems(url: str) -> list[str]:
    from sqlalchemy.engine import make_url

    if not url.startswith("postgres"):
        return []
    u = make_url(url.replace("postgres://", "postgresql://", 1))
    mode = u.query.get("sslmode", "require")
    if (u.host or "") not in _LOCAL_HOSTS and mode not in _TLS_OK:
        return [f"DATABASE_URL sslmode={mode} is not allowed; use require, verify-ca or verify-full"]
    return []


def cors_origins(raw: str) -> list[str]:
    """Item 27: exact origins only. "*" and wildcards are dropped."""
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip() and "*" not in o]


def cors_problems(raw: str) -> list[str]:
    bad = [o.strip() for o in raw.split(",") if "*" in o]
    return [f"ALLOWED_ORIGINS must list exact sites, not {bad[0]!r}"] if bad else []


def check_secrets(s: Settings) -> None:
    """Stop with a clear error, naming the setting but never its value."""
    required = {n.strip().lower() for n in s.required_secrets.split(",") if n.strip()} | {"jwt_secret"}
    problems = []
    for field in _SECRET_FIELDS:
        value = getattr(s, field)
        if field in required and not value.strip():
            problems.append(f"{field.upper()} is missing")
        elif value.strip() and _weak(value):
            problems.append(f"{field.upper()} is too short or a placeholder "
                            f"(needs {MIN_SECRET_LENGTH}+ characters)")
    if s.jwt_algorithm not in ALLOWED_JWT_ALGORITHMS:
        problems.append(f"JWT_ALGORITHM must be one of {', '.join(sorted(ALLOWED_JWT_ALGORITHMS))}")
    problems += _data_key_problems(s.data_keys, required="data_keys" in required)
    problems += database_tls_problems(s.database_url)
    problems += cors_problems(s.allowed_origins)
    if problems:
        raise MissingSecretError(
            "Refusing to start: " + "; ".join(problems)
            + ". Set them as environment variables (or ENV=development for local work).")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.jwt_algorithm not in ALLOWED_JWT_ALGORITHMS:
        raise MissingSecretError(f"Refusing to start: JWT_ALGORITHM must be one of {sorted(ALLOWED_JWT_ALGORITHMS)}.")
    if s.is_development:
        if _weak(s.jwt_secret):
            import secrets

            s.jwt_secret = secrets.token_urlsafe(48)
    else:
        check_secrets(s)
        # Item 19: no API docs or verbose (DEBUG) logs outside development.
        s.debug = False
    return s


settings = get_settings()
