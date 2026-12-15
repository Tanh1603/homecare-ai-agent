"""Bounded, model-safe evidence records produced by business tools."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homecare_ai.clients.homecare.client import GatewayResult, ReadStatus
from homecare_ai.clients.homecare.schemas import PageData


@dataclass(frozen=True)
class ReadResult:
    status: ReadStatus
    operation: str
    items: tuple[dict[str, Any], ...] = ()
    page: int | None = None
    total_pages: int | None = None
    trace_id: str | None = None
    truncated: bool = False
    retries: int = 0
    latency_ms: int = 0


def failed(result: GatewayResult[Any], operation: str) -> ReadResult:
    return ReadResult(
        result.status,
        operation,
        trace_id=result.trace_id,
        retries=result.retries,
        latency_ms=result.latency_ms,
    )


def project_page(
    result: GatewayResult[Any],
    operation: str,
    project: Callable[[Any], dict[str, Any]],
) -> ReadResult:
    if result.status is not ReadStatus.OK:
        return failed(result, operation)
    try:
        data = result.data
        if not isinstance(data, PageData):
            raise TypeError("malformed page")
        items = tuple(project(item) for item in data.items)
        return ReadResult(
            ReadStatus.OK if items else ReadStatus.EMPTY,
            operation,
            items,
            data.pagination.page,
            data.pagination.totalPages,
            result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return ReadResult(
            ReadStatus.UNAVAILABLE,
            operation,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )


def project_list(
    result: GatewayResult[Any],
    operation: str,
    project: Callable[[Any], dict[str, Any]],
    maximum: int = 100,
) -> ReadResult:
    if result.status is not ReadStatus.OK:
        return failed(result, operation)
    try:
        if not isinstance(result.data, list) or len(result.data) > maximum:
            raise ValueError("invalid or oversized list")
        items = tuple(project(item) for item in result.data)
        return ReadResult(
            ReadStatus.OK if items else ReadStatus.EMPTY,
            operation,
            items,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return ReadResult(
            ReadStatus.UNAVAILABLE,
            operation,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )


def project_one(
    result: GatewayResult[Any],
    operation: str,
    project: Callable[[Any], dict[str, Any]],
) -> ReadResult:
    if result.status is not ReadStatus.OK:
        return failed(result, operation)
    try:
        return ReadResult(
            ReadStatus.OK,
            operation,
            (project(result.data),),
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return ReadResult(
            ReadStatus.UNAVAILABLE,
            operation,
            trace_id=result.trace_id,
            retries=result.retries,
            latency_ms=result.latency_ms,
        )


def text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("invalid text")
    return value


def optional_text(value: Any) -> str | None:
    return None if value is None else text(value)


def nonnegative_int(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("invalid number")
    return value


def valid_page(page: int, size: int) -> bool:
    return (
        isinstance(page, int)
        and not isinstance(page, bool)
        and page >= 1
        and isinstance(size, int)
        and not isinstance(size, bool)
        and 1 <= size <= 100
    )


def optional_int(value: Any) -> int | None:
    return None if value is None else nonnegative_int(value)


def optional_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("invalid float")
    number = float(value)
    if number < 0.0:
        raise ValueError("invalid float")
    return number
