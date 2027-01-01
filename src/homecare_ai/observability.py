"""Small request correlation context and PII/secret log redaction."""

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from uuid import uuid4

_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)

_REDACT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
        "[REDACTED_JWT]",
    ),
    (
        re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}"),
        r"\1[REDACTED_TOKEN]",
    ),
    (
        re.compile(
            r"(?i)(X-Internal-Gateway-Secret|X-HomeCare-Gateway-Secret|api[_-]?key|password|secret)"
            r"(\s*[:=]\s*['\"]?)[^\s,'\";}]{4,}"
        ),
        r"\1\2[REDACTED]",
    ),
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){8,10}\b"),
        "[REDACTED_PHONE]",
    ),
    (
        re.compile(r"(?i)(image_base64['\"]?\s*[:=]\s*['\"]?)[A-Za-z0-9+/=]{64,}"),
        r"\1[REDACTED_IMAGE]",
    ),
)


def redact_sensitive_text(value: str) -> str:
    """Scrub JWTs, tokens, secrets, emails, phones, and base64 images from log strings."""
    cleaned = value
    for pattern, replacement in _REDACT_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


class SecretRedactingFilter(logging.Filter):
    """Logging filter that redacts credentials and personal contact details in place."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:  # noqa: BLE001 - never drop or crash logging on bad args
            return True
        sanitized = redact_sensitive_text(rendered)
        if sanitized != rendered:
            record.msg = sanitized
            record.args = None
        return True


def configure_safe_logging(level: str = "INFO") -> None:
    """Attach SecretRedactingFilter to root handlers (idempotent)."""
    root = logging.getLogger()
    root.setLevel(level)
    if not any(isinstance(f, SecretRedactingFilter) for f in root.filters):
        root.addFilter(SecretRedactingFilter())
    for handler in root.handlers:
        if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
            handler.addFilter(SecretRedactingFilter())


def current_correlation_id() -> str | None:
    return _correlation_id.get()


def normalize_correlation_id(value: str | None) -> str:
    candidate = value.strip() if isinstance(value, str) else ""
    if candidate and _CORRELATION_ID_RE.fullmatch(candidate):
        return candidate
    return str(uuid4())


@contextmanager
def correlation_scope(value: str | None = None) -> Iterator[str]:
    correlation_id = normalize_correlation_id(value)
    token: Token[str | None] = _correlation_id.set(correlation_id)
    try:
        yield correlation_id
    finally:
        _correlation_id.reset(token)
