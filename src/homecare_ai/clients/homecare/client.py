"""Bounded HTTP transport for the authenticated HomeCare Gateway client."""

from dataclasses import dataclass
from typing import Any, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import TypeAdapter, ValidationError

from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.clients.homecare.schemas import PageData

T = TypeVar("T")
_OBJECT_ADAPTER: TypeAdapter[dict[str, Any]] = TypeAdapter(dict[str, Any])
_LIST_ADAPTER: TypeAdapter[list[dict[str, Any]]] = TypeAdapter(list[dict[str, Any]])


@dataclass(frozen=True)
class GatewayResult[T]:
    status: ReadStatus
    data: T | None = None
    trace_id: str | None = None


class HomeCareClient:
    """Transport only; callers provide an already scoped HTTPX client."""

    def __init__(self, client: httpx.AsyncClient, read_limit: int = 16) -> None:
        if not 1 <= read_limit <= 100:
            raise ValueError("read_limit must be between 1 and 100")
        self._client = client
        self._read_limit = read_limit
        self._calls = 0

    @property
    def calls(self) -> int:
        return self._calls

    async def get(
        self, path: str, params: dict[str, str | int] | None = None
    ) -> GatewayResult[Any]:
        if not _valid_path(path) or not _valid_params(params):
            return GatewayResult(ReadStatus.INVALID)
        if self._calls >= self._read_limit:
            return GatewayResult(ReadStatus.UNAVAILABLE)
        self._calls += 1
        try:
            response = await self._client.get(path, params=params)
        except httpx.RequestError:
            return GatewayResult(ReadStatus.UNAVAILABLE)
        if response.status_code == 400:
            return GatewayResult(ReadStatus.INVALID)
        if response.status_code == 401:
            return GatewayResult(ReadStatus.REAUTH_REQUIRED)
        if response.status_code in {403, 404}:
            return GatewayResult(ReadStatus.INACCESSIBLE)
        if response.status_code != 200:
            return GatewayResult(ReadStatus.UNAVAILABLE)
        try:
            body: Any = response.json()
            if not isinstance(body, dict) or body.get("success") is not True:
                raise ValueError("invalid response envelope")
            trace_id = body.get("traceId")
            if trace_id is not None and not isinstance(trace_id, str):
                raise ValueError("invalid trace ID")
            return GatewayResult(ReadStatus.OK, body.get("data"), trace_id)
        except (ValueError, TypeError):
            return GatewayResult(ReadStatus.UNAVAILABLE)


def parse_page(
    result: GatewayResult[Any], expected_page: int, expected_size: int
) -> GatewayResult[PageData]:
    if result.status is not ReadStatus.OK:
        return GatewayResult(result.status, trace_id=result.trace_id)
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
        return GatewayResult(ReadStatus.OK, page, result.trace_id)
    except (ValidationError, ValueError, TypeError):
        return GatewayResult(ReadStatus.UNAVAILABLE, trace_id=result.trace_id)


def parse_object(result: GatewayResult[Any]) -> GatewayResult[dict[str, Any]]:
    if result.status is not ReadStatus.OK:
        return GatewayResult(result.status, trace_id=result.trace_id)
    try:
        data = _OBJECT_ADAPTER.validate_python(result.data)
        return GatewayResult(ReadStatus.OK, data, result.trace_id)
    except ValidationError:
        return GatewayResult(ReadStatus.UNAVAILABLE, trace_id=result.trace_id)


def parse_list(
    result: GatewayResult[Any], maximum: int = 100
) -> GatewayResult[list[dict[str, Any]]]:
    if result.status is not ReadStatus.OK:
        return GatewayResult(result.status, trace_id=result.trace_id)
    try:
        items = _LIST_ADAPTER.validate_python(result.data)
        if len(items) > maximum:
            raise ValueError("oversized response")
        return GatewayResult(ReadStatus.OK, items, result.trace_id)
    except (ValidationError, ValueError):
        return GatewayResult(ReadStatus.UNAVAILABLE, trace_id=result.trace_id)


def _valid_path(path: str) -> bool:
    if not isinstance(path, str) or not path.startswith("/api/v1/"):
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
