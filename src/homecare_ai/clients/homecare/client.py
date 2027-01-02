"""Pure HTTP transport for the authenticated HomeCare Gateway, wired through thin ToolGateway."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, TypeVar

import httpx
from pydantic import TypeAdapter, ValidationError

from homecare_ai.cancellation import CancellationToken
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.clients.homecare.gateway import (
    GatewayResult,
    ToolGateway,
    UpstreamCircuitBreaker,
    valid_backend_params,
    valid_backend_path,
)
from homecare_ai.clients.homecare.schemas import PageData

T = TypeVar("T")
_OBJECT_ADAPTER: TypeAdapter[dict[str, Any]] = TypeAdapter(dict[str, Any])
_LIST_ADAPTER: TypeAdapter[list[dict[str, Any]]] = TypeAdapter(list[dict[str, Any]])


class HomeCareClient:
    """Pure HTTP transport; middleware (budget, CB, retry, normalization) lives in ToolGateway."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        read_limit: int | None = None,
        headers: Mapping[str, str] | None = None,
        *,
        gateway: ToolGateway | None = None,
        circuit_breaker: UpstreamCircuitBreaker | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        if gateway is not None and (
            read_limit is not None
            or circuit_breaker is not None
            or timeout_seconds is not None
        ):
            raise ValueError(
                "Cannot specify read_limit, circuit_breaker, or timeout_seconds when passing a custom gateway"
            )
        effective_read_limit = 16 if read_limit is None else read_limit
        if not 1 <= effective_read_limit <= 100:
            raise ValueError("read_limit must be between 1 and 100")
        self._client = client
        self._headers = dict(headers) if headers else None
        self._gateway = gateway or ToolGateway(
            read_limit=effective_read_limit,
            timeout_seconds=10.0 if timeout_seconds is None else timeout_seconds,
            circuit_breaker=circuit_breaker,
        )

    @property
    def calls(self) -> int:
        return self._gateway.calls

    @property
    def gateway(self) -> ToolGateway:
        return self._gateway

    def bind_execution_context(
        self,
        cancel_token: CancellationToken | None = None,
        deadline_at: datetime | None = None,
    ) -> None:
        self._gateway.bind_execution_context(cancel_token, deadline_at)

    async def send_raw_get(
        self,
        path: str,
        params: dict[str, str | int] | None = None,
        timeout_seconds: float | None = None,
    ) -> httpx.Response:
        """Pure single-attempt HTTP GET transport (no retry/circuit-breaker logic)."""
        if timeout_seconds is not None:
            return await self._client.get(
                path, params=params, headers=self._headers, timeout=timeout_seconds
            )
        return await self._client.get(path, params=params, headers=self._headers)

    async def get(
        self,
        path: str,
        params: dict[str, str | int] | None = None,
        *,
        allow_missing: bool = False,
        count_call: bool = True,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> GatewayResult[Any]:
        return await self._gateway.execute_backend_get(
            self.send_raw_get,
            path,
            params,
            allow_missing=allow_missing,
            count_call=count_call,
            read_only=True,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )


_valid_path = valid_backend_path
_valid_params = valid_backend_params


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
