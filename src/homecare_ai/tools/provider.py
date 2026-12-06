"""Model-facing catalog discovery and confirmed-area provider reads."""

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
    project_page,
    text,
)
from homecare_ai.tools.references import ResourceType

MAX_CATALOG_PAGE_SIZE = 50


def _offering(
    item: Any, ctx: RunContext[HomeCareContext], category: str | None
) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TypeError("invalid offering")
    if item.get("active") is not True or item.get("publicationStatus") != "PUBLISHED":
        raise ValueError("unpublished offering")
    item_category = text(item["category"])
    if category and item_category.casefold() != category.casefold():
        raise ValueError("category mismatch")
    return {
        "ref": ctx.deps.refs.issue(ResourceType.OFFERING, UUID(text(item["id"]))),
        "providerRef": ctx.deps.refs.issue(
            ResourceType.PROVIDER, UUID(text(item["providerId"]))
        ),
        "providerName": optional_text(item.get("providerName")),
        "name": text(item["name"]),
        "category": item_category,
        "priceType": text(item["priceType"]),
        "basePrice": nonnegative_int(item["basePrice"]),
        "inspectionFee": optional_int(item.get("inspectionFee")),
        "inspectionFeePolicy": optional_text(item.get("inspectionFeePolicy")),
        "priceVersion": nonnegative_int(item["priceVersion"]),
    }


async def search_services(
    ctx: RunContext[HomeCareContext],
    category: str | None = None,
    query: str | None = None,
    provider_ref: str | None = None,
    page: int = 1,
    size: int = 20,
) -> str:
    """Browse active published service offerings."""
    if not _valid_page(page, size) or size > MAX_CATALOG_PAGE_SIZE:
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))
    if category is not None and not category.strip():
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))
    if query is not None and not query.strip():
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))
    provider_id = None
    if provider_ref is not None:
        provider_id = ctx.deps.refs.resolve(
            provider_ref, ResourceType.PROVIDER, ctx.deps.refs.actor_id
        )
        if provider_id is None:
            return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "services"))
    result = await ctx.deps.clients.provider.search_services(
        category.strip() if category else None,
        query.strip() if query else None,
        provider_id,
        page,
        size,
    )
    return ctx.deps.record(
        project_page(
            result,
            "services",
            lambda item: _offering(item, ctx, category),
        )
    )


async def find_eligible_providers(
    ctx: RunContext[HomeCareContext], category: str
) -> str:
    """Find qualified offerings for a confirmed area without claiming availability."""
    area = ctx.deps.confirmed_area
    if (
        not isinstance(category, str)
        or not category.strip()
        or area is None
        or not ((area.province_code or "").strip() or (area.ward_code or "").strip())
    ):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "eligible_services"))
    result = await ctx.deps.clients.provider.find_eligible_services(
        category.strip(), area
    )
    return ctx.deps.record(
        project_list(
            result,
            "eligible_services",
            lambda item: _offering(item, ctx, category.strip()),
            maximum=100,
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


PROVIDER_TOOLS = [search_services, find_eligible_providers]
