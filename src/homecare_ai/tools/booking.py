"""Model-facing read tools for requests, quotations, bookings, and payments."""

from typing import Any
from uuid import UUID

from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.evidence import (
    ReadResult,
    nonnegative_int,
    optional_int,
    optional_text,
    project_list,
    project_one,
    project_page,
    text,
)
from homecare_ai.tools.references import ResourceType


def _request(item: Any, ctx: RunContext[HomeCareContext]) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TypeError("invalid request")
    return {
        "ref": ctx.deps.refs.issue(
            ResourceType.SERVICE_REQUEST, UUID(text(item["id"]))
        ),
        "requestType": optional_text(item.get("requestType")),
        "serviceCategory": optional_text(item.get("serviceCategory")),
        "status": text(item["status"]),
        "issueDescription": optional_text(item.get("issueDescription")),
        "preferredStart": optional_text(item.get("preferredStart")),
        "preferredEnd": optional_text(item.get("preferredEnd")),
        "priceType": optional_text(item.get("priceType")),
        "agreedFixedPrice": optional_int(item.get("agreedFixedPrice")),
        "inspectionFee": nonnegative_int(item.get("inspectionFee", 0)),
        "inspectionFeePolicy": optional_text(item.get("inspectionFeePolicy")),
    }


def _quotation(item: Any, ctx: RunContext[HomeCareContext]) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TypeError("invalid quotation")
    return {
        "ref": ctx.deps.refs.issue(ResourceType.QUOTATION, UUID(text(item["id"]))),
        "quoteKind": optional_text(item.get("quoteKind")),
        "version": nonnegative_int(item["version"]),
        "currency": text(item["currency"]),
        "itemsTotal": nonnegative_int(item["itemsTotal"]),
        "inspectionFeePaid": nonnegative_int(item["inspectionFeePaid"]),
        "inspectionFeeCredit": nonnegative_int(item["inspectionFeeCredit"]),
        "totalDueAfterCredit": nonnegative_int(item["totalDueAfterCredit"]),
        "validUntil": optional_text(item.get("validUntil")),
        "status": text(item["status"]),
        "createdAt": optional_text(item.get("createdAt")),
    }


def _booking(item: Any, ctx: RunContext[HomeCareContext]) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TypeError("invalid booking")
    updates = item.get("workUpdates", [])
    if not isinstance(updates, list):
        raise TypeError("invalid work update list")
    return {
        "ref": ctx.deps.refs.issue(ResourceType.BOOKING, UUID(text(item["id"]))),
        "serviceName": optional_text(item.get("serviceName")),
        "providerName": optional_text(item.get("providerName")),
        "technicianName": optional_text(item.get("assignedTechnicianName")),
        "status": text(item["status"]),
        "purpose": optional_text(item.get("purpose")),
        "preferredStart": optional_text(item.get("preferredStart")),
        "preferredEnd": optional_text(item.get("preferredEnd")),
        "quotedPrice": nonnegative_int(item.get("quotedPrice", 0)),
        "completionSummary": optional_text(item.get("completionSummary")),
        "updatedAt": optional_text(item.get("updatedAt")),
        "workUpdates": [_work_update(update) for update in updates],
    }


def _work_update(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TypeError("invalid work update")
    return {
        "kind": optional_text(item.get("kind")),
        "extraCost": optional_int(item.get("extraCost")),
        "extraCostStatus": optional_text(item.get("extraCostStatus")),
        "createdAt": optional_text(item.get("createdAt")),
    }


async def list_service_requests(
    ctx: RunContext[HomeCareContext], page: int = 1, size: int = 20
) -> str:
    """List service requests visible to the authenticated customer."""
    if not _valid_page(page, size):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "requests"))
    result = await ctx.deps.clients.booking.list_service_requests(page, size)
    return ctx.deps.record(
        project_page(result, "requests", lambda item: _request(item, ctx))
    )


async def get_service_request(
    ctx: RunContext[HomeCareContext], request_ref: str
) -> str:
    """Read a request selected from this run's customer-owned list."""
    request_id = ctx.deps.refs.resolve(
        request_ref, ResourceType.SERVICE_REQUEST, ctx.deps.refs.actor_id
    )
    if request_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "request_details"))
    return ctx.deps.record(
        project_one(
            await ctx.deps.clients.booking.get_service_request(request_id),
            "request_details",
            lambda item: _request(item, ctx),
        )
    )


async def list_quotations(ctx: RunContext[HomeCareContext], request_ref: str) -> str:
    """Read Java-issued quotation versions for a customer-owned request."""
    request_id = ctx.deps.refs.resolve(
        request_ref, ResourceType.SERVICE_REQUEST, ctx.deps.refs.actor_id
    )
    if request_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "quotations"))
    return ctx.deps.record(
        project_list(
            await ctx.deps.clients.booking.list_quotations(request_id),
            "quotations",
            lambda item: _quotation(item, ctx),
        )
    )


async def list_revised_quotations(
    ctx: RunContext[HomeCareContext], booking_ref: str
) -> str:
    """Read provider revisions attached to a customer-owned booking."""
    booking_id = ctx.deps.refs.resolve(
        booking_ref, ResourceType.BOOKING, ctx.deps.refs.actor_id
    )
    if booking_id is None:
        return ctx.deps.record(
            ReadResult(ReadStatus.INACCESSIBLE, "revised_quotations")
        )
    return ctx.deps.record(
        project_list(
            await ctx.deps.clients.booking.list_revised_quotations(booking_id),
            "revised_quotations",
            lambda item: _quotation(item, ctx),
        )
    )


async def list_bookings(
    ctx: RunContext[HomeCareContext],
    page: int = 1,
    size: int = 20,
    status: str | None = None,
) -> str:
    """List bookings visible to the authenticated customer."""
    if not _valid_page(page, size):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "bookings"))
    result = await ctx.deps.clients.booking.list_bookings(page, size, status)
    return ctx.deps.record(
        project_page(result, "bookings", lambda item: _booking(item, ctx))
    )


async def get_booking(ctx: RunContext[HomeCareContext], booking_ref: str) -> str:
    """Read booking progress selected from this run's customer-owned list."""
    booking_id = ctx.deps.refs.resolve(
        booking_ref, ResourceType.BOOKING, ctx.deps.refs.actor_id
    )
    if booking_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "booking_details"))
    return ctx.deps.record(
        project_one(
            await ctx.deps.clients.booking.get_booking(booking_id),
            "booking_details",
            lambda item: _booking(item, ctx),
        )
    )


async def get_payment_summary(
    ctx: RunContext[HomeCareContext], booking_ref: str
) -> str:
    """Read HomeCare payment totals; these are not bank-verified."""
    booking_id = ctx.deps.refs.resolve(
        booking_ref, ResourceType.BOOKING, ctx.deps.refs.actor_id
    )
    if booking_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "payment_summary"))

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise TypeError("invalid payment summary")
        entries = item.get("entries", [])
        if not isinstance(entries, list):
            raise TypeError("invalid payment entries")
        return {
            "purpose": optional_text(item.get("purpose")),
            "currency": text(item["currency"]),
            "expected": nonnegative_int(item["expected"]),
            "collected": nonnegative_int(item["collected"]),
            "refunded": nonnegative_int(item["refunded"]),
            "outstanding": nonnegative_int(item["outstanding"]),
            "recordedPayments": len(entries),
            "evidenceNote": "Số tiền được ghi nhận trong sổ HomeCare; không xác minh giao dịch ngân hàng.",
        }

    return ctx.deps.record(
        project_one(
            await ctx.deps.clients.booking.get_payment_summary(booking_id),
            "payment_summary",
            project,
        )
    )


def _valid_page(page: int, size: int) -> bool:
    return (
        isinstance(page, int)
        and not isinstance(page, bool)
        and page >= 1
        and isinstance(size, int)
        and not isinstance(size, bool)
        and 1 <= size <= 100
    )


BOOKING_TOOLS = [
    list_service_requests,
    get_service_request,
    list_quotations,
    list_bookings,
    get_booking,
    list_revised_quotations,
    get_payment_summary,
]
