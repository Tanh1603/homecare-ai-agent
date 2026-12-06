"""Model-facing reads for Java-owned review eligibility and records."""

from typing import Any
from uuid import UUID

from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.evidence import (
    ReadResult,
    nonnegative_int,
    optional_text,
    project_one,
    text,
)
from homecare_ai.tools.references import ResourceType


def _review(item: Any, ctx: RunContext[HomeCareContext]) -> dict[str, Any] | None:
    if item is None:
        return None
    if not isinstance(item, dict):
        raise TypeError("invalid review")
    return {
        "ref": ctx.deps.refs.issue(ResourceType.REVIEW, UUID(text(item["id"]))),
        "rating": nonnegative_int(item["rating"]),
        "status": text(item["status"]),
        "createdAt": optional_text(item.get("createdAt")),
        "editableUntil": optional_text(item.get("editableUntil")),
    }


async def check_review_eligibility(
    ctx: RunContext[HomeCareContext], booking_ref: str
) -> str:
    """Read whether Java permits a review for a completed booking."""
    booking_id = ctx.deps.refs.resolve(
        booking_ref, ResourceType.BOOKING, ctx.deps.refs.actor_id
    )
    if booking_id is None:
        return ctx.deps.record(
            ReadResult(ReadStatus.INACCESSIBLE, "review_eligibility")
        )

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict) or not isinstance(item.get("eligible"), bool):
            raise TypeError("invalid review eligibility")
        return {
            "eligible": item["eligible"],
            "reasonCode": optional_text(item.get("reasonCode")),
            "acceptedAt": optional_text(item.get("acceptedAt")),
            "reviewDeadlineAt": optional_text(item.get("reviewDeadlineAt")),
            "existingReview": _review(item.get("existingReview"), ctx),
        }

    return ctx.deps.record(
        project_one(
            await ctx.deps.clients.review.get_review_eligibility(booking_id),
            "review_eligibility",
            project,
        )
    )


async def get_service_review(ctx: RunContext[HomeCareContext], booking_ref: str) -> str:
    """Read a persisted review for a customer-owned booking."""
    booking_id = ctx.deps.refs.resolve(
        booking_ref, ResourceType.BOOKING, ctx.deps.refs.actor_id
    )
    if booking_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "service_review"))
    return ctx.deps.record(
        project_one(
            await ctx.deps.clients.review.get_review_by_booking(booking_id),
            "service_review",
            lambda item: _review(item, ctx) or _raise_missing_review(),
        )
    )


def _raise_missing_review() -> dict[str, Any]:
    raise ValueError("review record missing")


REVIEW_TOOLS = [check_review_eligibility, get_service_review]
