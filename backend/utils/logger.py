"""Central logging configuration.

Item 19: no passwords, tokens or API keys in logs. Every log line (ours and
uvicorn's, including tracebacks) passes through ``redact`` before it is
written: bearer tokens, JWTs, provider API keys, ``password=…``-style pairs and
the exact values of our configured secrets are replaced with ``[redacted]``.
"""
import logging
import re

from backend.config import settings

R = "[redacted]"
_PATTERNS = [
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer " + R),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"), R),          # JWTs
    (re.compile(r"\bsk-ant-[A-Za-z0-9_-]{8,}"), R),                                            # Anthropic
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"), R),                                              # Google
    (re.compile(r"\benc:[A-Za-z0-9_-]{1,16}:[A-Za-z0-9_=-]{16,}"), R),                         # encrypted values
    (re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|x-api-key|token|refresh_token|access_token"
                r"|sanadi_refresh|sanadi_scan|data_keys)(\"?\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s\"',;&}]+)"),
     r"\1\2" + R),
]
_MIN_LITERAL = 8


def _configured_secrets() -> list[str]:
    values = [settings.jwt_secret, settings.anthropic_api_key, settings.gemini_api_key,
              settings.vitallens_api_key, settings.provider_invite_code]
    for part in (settings.data_keys or "").split(","):
        values.append(part.partition(":")[2])
    return sorted({v.strip() for v in values if v and len(v.strip()) >= _MIN_LITERAL}, key=len, reverse=True)


def redact(text: str) -> str:
    if not text:
        return text
    for secret in _configured_secrets():
        text = text.replace(secret, R)
    for rx, repl in _PATTERNS:
        text = rx.sub(repl, text)
    return text


class RedactingFormatter(logging.Formatter):
    """Wraps another formatter and redacts its full output (incl. tracebacks)."""

    def __init__(self, inner: logging.Formatter | None = None):
        super().__init__()
        self.inner = inner or logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        return redact(self.inner.format(record))


def _wrap(handler: logging.Handler) -> None:
    if not isinstance(handler.formatter, RedactingFormatter):
        handler.setFormatter(RedactingFormatter(handler.formatter))


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.DEBUG if settings.debug else logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    )
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "sqlalchemy.engine", "httpx"):
        for handler in logging.getLogger(name).handlers:
            _wrap(handler)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
