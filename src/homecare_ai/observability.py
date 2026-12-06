"""Small request correlation context shared by service modules."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from uuid import uuid4

_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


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
