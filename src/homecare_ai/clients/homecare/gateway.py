"""Thin ToolGateway wrapping HomeCare's 2 existing adapters (Backend HTTP + Web Search).

Middleware order (fixed):
1. Cancellation / DeadlineCheck
2. BudgetGuard (run deadline, tool_calls_limit, read budget)
3. InputSchemaValidator (validation/4xx NEVER count toward circuit breaker)
4. PerUpstreamCircuitBreaker (isolated per upstream; 1 failure per logical call after retries exhaust;
   NEVER counts CancelledError, 4xx, or InputSchemaValidator)
5. TimeoutAndReadOnlyRetry (read-only only; NEVER retries 4xx, cancelled, or past-deadline calls)
6. ToolAdapter (HomeCareClient pure HTTP transport or WebSearch callable)
7. OutputSchemaValidator (envelope/schema check + safe unknown-enum fallback)
8. ErrorNormalizer (maps OK/EMPTY/REAUTH_REQUIRED/INACCESSIBLE/UNAVAILABLE/INVALID + metrics)
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic, perf_counter
from typing import Any
from urllib.parse import urlsplit

import httpx

from homecare_ai.cancellation import CancellationToken, RunCancelledError
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.metrics import METRICS

_RETRYABLE_SERVER_STATUSES = frozenset({429, 502, 503, 504})
_DEFAULT_MAX_READ_ONLY_RETRIES = 2
READ_ONLY_OPERATIONS = frozenset(
    {
        "search_services",
        "find_eligible_services",
        "list_service_categories",
        "get_service_availability",
    }
)


@dataclass(frozen=True)
class GatewayResult[T]:
    status: ReadStatus
    data: T | None = None
    trace_id: str | None = None
    retries: int = 0
    latency_ms: int = 0
    upstream: str | None = None


def safe_enum_label(
    value: object, known_labels: Mapping[str, str], *, fallback_prefix: str = "Khác"
) -> str:
    """Safely map backend enum strings without crashing or letting LLM guess unknown values."""
    if not isinstance(value, str) or not value.strip():
        return "Không xác định"
    key = value.strip().upper()
    if key in known_labels:
        return known_labels[key]
    return f"{fallback_prefix} ({key})"


def upstream_for_path(path: str) -> str:
    """Derive logical upstream service name from Gateway API path for isolated circuit breaking."""
    lower = path.lower()
    if any(
        seg in lower
        for seg in ("/devices", "/warranties", "/maintenance", "/addresses")
    ):
        return "household"
    if any(seg in lower for seg in ("/services", "/service-categories", "/providers")):
        return "provider"
    if any(
        seg in lower
        for seg in ("/service-requests", "/quotations", "/bookings", "/payments")
    ):
        return "booking"
    if any(seg in lower for seg in ("/products", "/orders", "/returns")):
        return "commerce"
    if "/reviews" in lower:
        return "review"
    return "gateway"


def valid_backend_path(path: str) -> bool:
    if not isinstance(path, str) or not path.startswith("/api/v1/"):
        return False
    if "?" in path or "#" in path or "%2e" in path.casefold():
        return False
    parts = urlsplit(path)
    return not parts.scheme and not parts.netloc and ".." not in parts.path.split("/")


def valid_backend_params(params: Mapping[str, str | int] | None) -> bool:
    if params is None:
        return True
    for key, value in params.items():
        if not key or len(key) > 64:
            return False
        if isinstance(value, bool):
            return False
        if isinstance(value, str) and len(value) > 200:
            return False
    return True


class UpstreamCircuitBreaker:
    """Per-upstream CLOSED/OPEN/HALF_OPEN circuit breaker (counts 1 failure per logical call)."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
    ) -> None:
        self._threshold = max(1, failure_threshold)
        self._recovery_seconds = max(1.0, recovery_timeout_seconds)
        self._lock = threading.Lock()
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}
        self._half_open_in_flight: set[str] = set()

    def state(self, upstream: str) -> str:
        with self._lock:
            return self._state_unlocked(upstream)

    def _state_unlocked(self, upstream: str) -> str:
        opened = self._opened_at.get(upstream)
        if opened is None:
            return "CLOSED"
        if monotonic() - opened >= self._recovery_seconds:
            return "HALF_OPEN"
        return "OPEN"

    def allow(self, upstream: str) -> bool:
        with self._lock:
            st = self._state_unlocked(upstream)
            if st == "OPEN":
                return False
            if st == "HALF_OPEN":
                if upstream in self._half_open_in_flight:
                    return False
                self._half_open_in_flight.add(upstream)
            return True

    def release_probe(self, upstream: str) -> None:
        """Release a HALF_OPEN probe slot if the call exited without recording success/failure."""
        with self._lock:
            self._half_open_in_flight.discard(upstream)

    def record_success(self, upstream: str) -> None:
        with self._lock:
            self._failures[upstream] = 0
            self._opened_at.pop(upstream, None)
            self._half_open_in_flight.discard(upstream)

    def record_upstream_failure(self, upstream: str) -> None:
        with self._lock:
            self._half_open_in_flight.discard(upstream)
            count = self._failures.get(upstream, 0) + 1
            self._failures[upstream] = count
            if count >= self._threshold:
                self._opened_at[upstream] = monotonic()
                METRICS.inc("circuit_breaker_trips_total", upstream=upstream)

    def failure_count(self, upstream: str) -> int:
        with self._lock:
            return self._failures.get(upstream, 0)


class ToolGateway:
    """Fixed 8-stage middleware pipeline for Backend HTTP and Web Search adapters."""

    def __init__(
        self,
        *,
        read_limit: int = 16,
        max_read_only_retries: int = _DEFAULT_MAX_READ_ONLY_RETRIES,
        timeout_seconds: float = 10.0,
        circuit_breaker: UpstreamCircuitBreaker | None = None,
        cancel_token: CancellationToken | None = None,
        deadline_at: datetime | None = None,
    ) -> None:
        if not 1 <= read_limit <= 100:
            raise ValueError("read_limit must be between 1 and 100")
        self._read_limit = read_limit
        self._max_retries = max(0, max_read_only_retries)
        self._timeout_seconds = max(0.05, timeout_seconds)
        self._cb = circuit_breaker or UpstreamCircuitBreaker()
        self._cancel_token = cancel_token
        self._deadline_at = deadline_at
        self._calls = 0

    @property
    def calls(self) -> int:
        return self._calls

    @property
    def circuit_breaker(self) -> UpstreamCircuitBreaker:
        return self._cb

    def bind_execution_context(
        self,
        cancel_token: CancellationToken | None = None,
        deadline_at: datetime | None = None,
    ) -> None:
        self._cancel_token = cancel_token
        self._deadline_at = deadline_at

    def _check_cancelled_or_deadline(self) -> None:
        if self._cancel_token is not None:
            self._cancel_token.raise_if_cancelled()
        if self._deadline_at is not None:
            target = (
                self._deadline_at.replace(tzinfo=UTC)
                if self._deadline_at.tzinfo is None
                else self._deadline_at.astimezone(UTC)
            )
            if datetime.now(UTC) >= target:
                raise RunCancelledError("deadline")

    async def execute_backend_get(
        self,
        adapter_call: Callable[
            [str, dict[str, str | int] | None, float], Awaitable[httpx.Response]
        ],
        path: str,
        params: dict[str, str | int] | None = None,
        *,
        allow_missing: bool = False,
        count_call: bool = True,
        read_only: bool = True,
        timeout_seconds: float | None = None,
    ) -> GatewayResult[Any]:
        upstream = upstream_for_path(path)
        started = perf_counter()

        # 1. Cancellation / DeadlineCheck
        self._check_cancelled_or_deadline()

        # 2. BudgetGuard
        if count_call and self._calls >= self._read_limit:
            return self._finalize(
                ReadStatus.UNAVAILABLE, upstream=upstream, started=started
            )

        # 3. InputSchemaValidator (NEVER counts toward circuit breaker)
        if not valid_backend_path(path) or not valid_backend_params(params):
            return self._finalize(
                ReadStatus.INVALID, upstream=upstream, started=started
            )

        # 4. PerUpstreamCircuitBreaker gate
        if not self._cb.allow(upstream):
            return self._finalize(
                ReadStatus.UNAVAILABLE, upstream=upstream, started=started
            )

        # 5. TimeoutAndReadOnlyRetry + 6. ToolAdapter
        retries = 0
        max_attempts = (self._max_retries + 1) if read_only else 1
        eff_timeout = (
            max(0.05, timeout_seconds)
            if timeout_seconds is not None
            else self._timeout_seconds
        )
        response: httpx.Response | None = None
        upstream_failed = False

        for attempt in range(max_attempts):
            try:
                self._check_cancelled_or_deadline()
            except (asyncio.CancelledError, RunCancelledError):
                self._cb.release_probe(upstream)
                raise
            if count_call:
                if self._calls >= self._read_limit:
                    break
                self._calls += 1
            try:
                response = await asyncio.wait_for(
                    adapter_call(path, params, eff_timeout),
                    timeout=eff_timeout,
                )
            except (asyncio.CancelledError, RunCancelledError):
                # Cancellation NEVER counts as an upstream circuit breaker failure.
                self._cb.release_probe(upstream)
                raise
            except (TimeoutError, httpx.RequestError):
                upstream_failed = True
                if attempt + 1 >= max_attempts or (
                    count_call and self._calls >= self._read_limit
                ):
                    break
                retries += 1
                await asyncio.sleep(0.05 * retries)
                continue

            if response.status_code in _RETRYABLE_SERVER_STATUSES:
                upstream_failed = True
                if attempt + 1 >= max_attempts or (
                    count_call and self._calls >= self._read_limit
                ):
                    break
                retries += 1
                await asyncio.sleep(0.05 * retries)
                continue

            upstream_failed = response.status_code >= 500 or response.status_code == 429
            break

        # Circuit breaker accounting: 1 failure per logical call after retries exhaust (never 4xx/validation/cancel).
        if response is None or upstream_failed:
            self._cb.record_upstream_failure(upstream)
        elif response.status_code < 500 and response.status_code != 429:
            self._cb.record_success(upstream)

        if response is None:
            return self._finalize(
                ReadStatus.UNAVAILABLE,
                upstream=upstream,
                started=started,
                retries=retries,
            )

        # 7. OutputSchemaValidator + 8. ErrorNormalizer
        header_trace = response.headers.get("X-Correlation-Id")
        code = response.status_code
        if code == 400:
            return self._finalize(
                ReadStatus.INVALID,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )
        if code == 401:
            return self._finalize(
                ReadStatus.REAUTH_REQUIRED,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )
        if code == 403:
            return self._finalize(
                ReadStatus.INACCESSIBLE,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )
        if code == 404:
            return self._finalize(
                ReadStatus.EMPTY if allow_missing else ReadStatus.INACCESSIBLE,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )
        if code == 429 or code >= 500:
            return self._finalize(
                ReadStatus.UNAVAILABLE,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )
        if code != 200:
            return self._finalize(
                ReadStatus.UNAVAILABLE,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )

        try:
            body = response.json()
        except ValueError:
            return self._finalize(
                ReadStatus.UNAVAILABLE,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )
        if not isinstance(body, dict) or body.get("success") is not True:
            return self._finalize(
                ReadStatus.UNAVAILABLE,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )
        raw_trace = body.get("traceId") or header_trace
        if raw_trace is not None and not isinstance(raw_trace, str):
            return self._finalize(
                ReadStatus.UNAVAILABLE,
                upstream=upstream,
                started=started,
                trace_id=header_trace,
                retries=retries,
            )
        return self._finalize(
            ReadStatus.OK,
            data=body.get("data"),
            upstream=upstream,
            started=started,
            trace_id=raw_trace,
            retries=retries,
        )

    async def execute_web_search[T](
        self,
        adapter_call: Callable[[], Awaitable[T]],
        *,
        timeout_seconds: float | None = None,
    ) -> GatewayResult[T]:
        """Run the external read-only web search adapter through the same middleware chain."""
        upstream = "web_search"
        started = perf_counter()
        self._check_cancelled_or_deadline()
        if self._calls >= self._read_limit:
            return self._finalize(
                ReadStatus.UNAVAILABLE, upstream=upstream, started=started
            )
        if not self._cb.allow(upstream):
            return self._finalize(
                ReadStatus.UNAVAILABLE, upstream=upstream, started=started
            )
        self._calls += 1
        eff_timeout = timeout_seconds or self._timeout_seconds
        try:
            result = await asyncio.wait_for(adapter_call(), timeout=eff_timeout)
        except (TimeoutError, httpx.RequestError, RuntimeError):
            self._cb.record_upstream_failure(upstream)
            return self._finalize(
                ReadStatus.UNAVAILABLE, upstream=upstream, started=started
            )
        except BaseException:
            self._cb.release_probe(upstream)
            raise
        self._cb.record_success(upstream)
        return self._finalize(
            ReadStatus.OK, data=result, upstream=upstream, started=started
        )

    def _finalize[T](
        self,
        status: ReadStatus,
        *,
        upstream: str,
        started: float,
        data: T | None = None,
        trace_id: str | None = None,
        retries: int = 0,
    ) -> GatewayResult[T]:
        elapsed_ms = round((perf_counter() - started) * 1000)
        METRICS.observe_ms("tool_latency_ms", float(elapsed_ms), upstream=upstream)
        METRICS.inc("tool_calls_total", upstream=upstream, status=status.value)
        return GatewayResult(
            status=status,
            data=data,
            trace_id=trace_id,
            retries=retries,
            latency_ms=elapsed_ms,
            upstream=upstream,
        )
