"""Bounded HTTP transport for the authenticated HomeCare Gateway client."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter
from typing import Any, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import TypeAdapter, ValidationError

from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.clients.homecare.schemas import PageData

T = TypeVar("T")
_OBJECT_ADAPTER: TypeAdapter[dict[str, Any]] = TypeAdapter(dict[str, Any])
_LIST_ADAPTER: TypeAdapter[list[dict[str, Any]]] = TypeAdapter(list[dict[str, Any]])
_TRANSIENT_STATUSES = frozenset({429, 502, 503, 504})
_MAX_TRANSIENT_RETRIES = 2


@dataclass(frozen=True)
class GatewayResult[T]:
    status: ReadStatus
    data: T | None = None
    trace_id: str | None = None
    retries: int = 0
    latency_ms: int = 0


class HomeCareClient:
    """Transport only; callers provide an already scoped HTTPX client."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        read_limit: int = 16,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        if not 1 <= read_limit <= 100:
            raise ValueError("read_limit must be between 1 and 100")
        self._client = client
        self._read_limit = read_limit
        self._headers = dict(headers) if headers else None
        self._calls = 0

    @property
    def calls(self) -> int:
        return self._calls

    async def get(
        self,
        path: str,
        params: dict[str, str | int] | None = None,
        *,
        allow_missing: bool = False,
        count_call: bool = True,
    ) -> GatewayResult[Any]:
        if not _valid_path(path) or not _valid_params(params):
            return GatewayResult(ReadStatus.INVALID)
        started = perf_counter()
        retries = 0
        response: httpx.Response | None = None
        while (not count_call and retries <= _MAX_TRANSIENT_RETRIES) or (
            count_call and self._calls < self._read_limit
        ):
            if count_call:
                self._calls += 1
            try:
                response = await self._client.get(
                    path, params=params, headers=self._headers
                )
            except httpx.RequestError:
                if retries >= _MAX_TRANSIENT_RETRIES or (
                    count_call and self._calls >= self._read_limit
                ):
                    return GatewayResult(
                        ReadStatus.UNAVAILABLE,
                        retries=retries,
                        latency_ms=round((perf_counter() - started) * 1000),
                    )
                retries += 1
                await asyncio.sleep(0.05 * retries)
                continue
            if response.status_code in _TRANSIENT_STATUSES:
                if retries >= _MAX_TRANSIENT_RETRIES or (
                    count_call and self._calls >= self._read_limit
                ):
                    return GatewayResult(
                        ReadStatus.UNAVAILABLE,
                        trace_id=response.headers.get("X-Correlation-Id"),
                        retries=retries,
                        latency_ms=round((perf_counter() - started) * 1000),
                    )
                retries += 1
                await asyncio.sleep(
                    _retry_delay(response.headers.get("Retry-After"), retries)
                )
                continue
            break
        elapsed_ms = round((perf_counter() - started) * 1000)
        if response is None:
            return GatewayResult(
                ReadStatus.UNAVAILABLE, retries=retries, latency_ms=elapsed_ms
            )
        header_trace = response.headers.get("X-Correlation-Id")
        if response.status_code == 400:
            return GatewayResult(
                ReadStatus.INVALID,
                trace_id=header_trace,
                retries=retries,
                latency_ms=elapsed_ms,
            )
        if response.status_code == 401:
            return GatewayResult(
                ReadStatus.REAUTH_REQUIRED,
                trace_id=header_trace,
                retries=retries,
                latency_ms=elapsed_ms,
            )
        if response.status_code == 404 and allow_missing:
            return GatewayResult(
                ReadStatus.EMPTY,
                trace_id=header_trace,
                retries=retries,
                latency_ms=elapsed_ms,
            )
        if response.status_code in {403, 404}:
            return GatewayResult(
                ReadStatus.INACCESSIBLE,
                trace_id=header_trace,
                retries=retries,
                latency_ms=elapsed_ms,
            )
        if response.status_code != 200:
            return GatewayResult(
                ReadStatus.UNAVAILABLE,
                trace_id=header_trace,
                retries=retries,
                latency_ms=elapsed_ms,
            )
        try:
            body: Any = response.json()
            if not isinstance(body, dict) or body.get("success") is not True:
                raise ValueError("invalid response envelope")
            trace_id = body.get("traceId") or header_trace
            if trace_id is not None and not isinstance(trace_id, str):
                raise ValueError("invalid trace ID")
            return GatewayResult(
                ReadStatus.OK,
                body.get("data"),
                trace_id,
                retries=retries,
                latency_ms=elapsed_ms,
            )
        except (ValueError, TypeError):
            return GatewayResult(
                ReadStatus.UNAVAILABLE,
                trace_id=header_trace,
                retries=retries,
                latency_ms=elapsed_ms,
            )


def _retry_delay(header: str | None, attempt: int) -> float:
    if header:
        try:
            seconds = float(header.strip())
            if seconds >= 0:
                return min(seconds, 1.0)
        except ValueError:
            pass
    return min(0.05 * attempt, 0.5)


def parse_page(
    result: GatewayResult[Any], expected_page: int, expected_size: int
) -> GatewayResult[PageData]:
    if result.status is not ReadStatus.OK:
        return GatewayResult(
            result.status,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    try:
        page = PageData.model_validate(result.data)
        metadata = page.pagination
        if (
            metadata.page != expected_page
            or metadata.size != expected_size
            or len(page.items) > expected_size
            or metadata.totalItems < len(page.items)
            or metadata.totalPages
            != (metadata.totalItems + expected_size - 1) // expected_size
        ):
            raise ValueError("inconsistent page response")
        return GatewayResult(
            ReadStatus.OK,
            page,
            result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    except (ValidationError, ValueError, TypeError):
        return GatewayResult(
            ReadStatus.UNAVAILABLE,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )


def parse_object(result: GatewayResult[Any]) -> GatewayResult[dict[str, Any]]:
    if result.status is not ReadStatus.OK:
        return GatewayResult(
            result.status,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    try:
        data = _OBJECT_ADAPTER.validate_python(result.data)
        return GatewayResult(
            ReadStatus.OK,
            data,
            result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    except ValidationError:
        return GatewayResult(
            ReadStatus.UNAVAILABLE,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )


def parse_list(
    result: GatewayResult[Any], maximum: int = 100
) -> GatewayResult[list[dict[str, Any]]]:
    if result.status is not ReadStatus.OK:
        return GatewayResult(
            result.status,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    try:
        items = _LIST_ADAPTER.validate_python(result.data)
        if len(items) > maximum:
            raise ValueError("oversized response")
        return GatewayResult(
            ReadStatus.OK,
            items,
            result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    except (ValidationError, ValueError):
        return GatewayResult(
            ReadStatus.UNAVAILABLE,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )


def _valid_path(path: str) -> bool:
    if not isinstance(path, str) or not path.startswith("/api/v1/"):
        return False
    if "?" in path or "#" in path or "%2e" in path.casefold():
        return False
    parsed = urlsplit(path)
    return (
        not parsed.scheme and not parsed.netloc and ".." not in parsed.path.split("/")
    )


def _valid_params(params: dict[str, str | int] | None) -> bool:
    return params is None or all(
        isinstance(key, str)
        and bool(key)
        and isinstance(value, (str, int))
        and not isinstance(value, bool)
        for key, value in params.items()
    )
