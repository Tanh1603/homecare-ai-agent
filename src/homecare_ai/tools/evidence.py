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


def failed(result: GatewayResult[Any], operation: str) -> ReadResult:
    return ReadResult(result.status, operation, trace_id=result.trace_id)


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
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return ReadResult(ReadStatus.UNAVAILABLE, operation)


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
        if not isinstance(result.data, dict):
            raise TypeError("invalid object")
        return ReadResult(
            ReadStatus.OK if items else ReadStatus.EMPTY,
            operation,
            items,
            trace_id=result.trace_id,
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return ReadResult(ReadStatus.UNAVAILABLE, operation)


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
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return ReadResult(ReadStatus.UNAVAILABLE, operation)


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


def optional_int(value: Any) -> int | None:
    return None if value is None else nonnegative_int(value)
