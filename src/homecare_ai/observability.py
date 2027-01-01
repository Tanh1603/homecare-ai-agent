"""Small request correlation context and PII/secret log redaction."""

import logging
import re
import traceback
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
            r"(\s*['\"]?\s*[:=]\s*['\"]?)[^\s,'\";}]{4,}"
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


_STANDARD_LOG_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


def _redact_value(value: object) -> object:
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        return {k: _redact_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(v) for v in value)
    return value


class SecretRedactingFilter(logging.Filter):
    """Logging filter that redacts credentials and PII across message, extras, and exc_text."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            sanitized = redact_sensitive_text(rendered)
            if sanitized != rendered:
                record.msg = sanitized
                record.args = None
            if (
                record.exc_info
                and not record.exc_text
                and isinstance(record.exc_info, tuple)
                and len(record.exc_info) == 3
            ):
                record.exc_text = "".join(
                    traceback.format_exception(*record.exc_info)
                ).rstrip()
            if record.exc_text:
                record.exc_text = redact_sensitive_text(record.exc_text)
            for attr_key, attr_val in list(record.__dict__.items()):
                if attr_key in _STANDARD_LOG_ATTRS:
                    continue
                redacted = _redact_value(attr_val)
                if redacted != attr_val:
                    record.__dict__[attr_key] = redacted
        except Exception:  # noqa: BLE001 - never drop or crash logging on bad args
            return True
        return True


def _attach_filter(target: logging.Logger | logging.Handler) -> None:
    if not any(isinstance(f, SecretRedactingFilter) for f in target.filters):
        target.addFilter(SecretRedactingFilter())


def configure_safe_logging(level: str = "INFO") -> None:
    """Initialize logging if unconfigured and attach SecretRedactingFilter to all handlers."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=level)
    root.setLevel(level)
    _attach_filter(root)
    for handler in root.handlers:
        _attach_filter(handler)
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(logger_name)
        _attach_filter(uv_logger)
        for handler in uv_logger.handlers:
            _attach_filter(handler)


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
