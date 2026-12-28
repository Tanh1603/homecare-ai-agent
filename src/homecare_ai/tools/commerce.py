"""Model-facing read-only commerce, compatibility, COD order, and return tools."""

from typing import Any
from uuid import UUID

from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.evidence import (
    ReadResult,
    optional_float,
    optional_int,
    optional_text,
    project_one,
    project_page,
    text,
    valid_page,
)
from homecare_ai.tools.provider import filter_catalog_read_result
from homecare_ai.tools.references import ResourceType

_ORDER_STATUSES = {
    "PENDING_PAYMENT",
    "CONFIRMED",
    "PAID",
    "PARTIALLY_FULFILLED",
    "DELIVERED",
    "FULFILLED",
    "CANCELLED",
    "EXPIRED",
    "REFUNDED",
}


def _clean_optional(value: str | None) -> tuple[bool, str | None]:
    if value is None:
        return True, None
    cleaned = value.strip()
    if not cleaned:
        return False, None
    return True, cleaned


async def search_products(
    ctx: RunContext[HomeCareContext],
    category: str | None = None,
    q: str | None = None,
    in_stock: bool | None = None,
    max_price_vnd: int | None = None,
    min_rating: float | None = None,
    page: int = 1,
    size: int = 20,
) -> str:
    """Search active HomeCare spare parts and products with optional budget/rating filters."""
    ok_cat, clean_cat = _clean_optional(category)
    ok_q, clean_q = _clean_optional(q)
    if not valid_page(page, size) or not ok_cat or not ok_q:
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "products"))
    if max_price_vnd is not None and max_price_vnd <= 0:
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "products"))
    if min_rating is not None and not (0.0 <= min_rating <= 5.0):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "products"))

    result = await ctx.deps.clients.commerce.list_products(
        page=page,
        size=size,
        category=clean_cat,
        query=clean_q,
        in_stock=in_stock,
    )

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise TypeError("invalid product")
        return {
            "ref": ctx.deps.refs.issue(ResourceType.PRODUCT, UUID(text(item["id"]))),
            "name": text(item.get("name")),
            "sku": optional_text(item.get("sku")),
            "category": optional_text(item.get("category")),
            "brand": optional_text(item.get("brand")),
            "model": optional_text(item.get("model")),
            "productType": optional_text(item.get("productType")),
            "merchantName": optional_text(item.get("merchantName")),
            "unitPrice": optional_int(item.get("unitPrice")),
            "availableQty": optional_int(item.get("availableQty")),
            "warrantyMonths": optional_int(item.get("warrantyMonths")),
            "returnWindowDays": optional_int(item.get("returnWindowDays")),
            "installable": bool(item.get("installable"))
            if item.get("installable") is not None
            else None,
            "ratingAvg": optional_float(item.get("ratingAvg")),
            "reviewCount": optional_int(item.get("reviewCount")),
            "status": optional_text(item.get("status")),
        }

    eff_max_price, eff_min_rating = ctx.deps.resolve_turn_catalog_filters(
        max_price_vnd, min_rating
    )
    projected = filter_catalog_read_result(
        project_page(result, "products", project),
        max_price_vnd=eff_max_price,
        min_rating=eff_min_rating,
        price_keys=("unitPrice",),
    )
    return ctx.deps.record(projected)


async def check_part_compatibility(
    ctx: RunContext[HomeCareContext],
    product_ref: str,
    device_type: str,
    device_brand: str,
    device_model: str,
) -> str:
    """Check whether a spare part from this run is compatible with a customer device."""
    part_id = ctx.deps.refs.resolve(
        product_ref, ResourceType.PRODUCT, ctx.deps.refs.actor_id
    )
    if part_id is None:
        return ctx.deps.record(
            ReadResult(ReadStatus.INACCESSIBLE, "part_compatibility")
        )
    dt = device_type.strip()
    db = device_brand.strip()
    dm = device_model.strip()
    if not dt or not db or not dm:
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "part_compatibility"))

    result = await ctx.deps.clients.commerce.check_compatibility(part_id, dt, db, dm)

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise TypeError("invalid compatibility")
        return {
            "compatibilityStatus": optional_text(item.get("status")),
            "compatibilitySource": optional_text(item.get("source")),
            "version": optional_text(item.get("version")),
        }

    return ctx.deps.record(project_one(result, "part_compatibility", project))


def _project_order_summary(
    item: Any, ctx: RunContext[HomeCareContext]
) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TypeError("invalid order")
    return {
        "ref": ctx.deps.refs.issue(ResourceType.ORDER, UUID(text(item["id"]))),
        "status": optional_text(item.get("status")),
        "paymentMethod": optional_text(item.get("paymentMethod")),
        "paymentStatus": optional_text(item.get("paymentStatus")),
        "totalAmount": optional_int(item.get("totalAmount")),
        "dispatchedAt": optional_text(item.get("dispatchedAt")),
        "codCollectedAmount": optional_int(item.get("codCollectedAmount")),
        "codCollectedAt": optional_text(item.get("codCollectedAt")),
        "deliveryFailureReason": optional_text(item.get("deliveryFailureReason")),
        "createdAt": optional_text(item.get("createdAt")),
    }


async def list_my_orders(
    ctx: RunContext[HomeCareContext],
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> str:
    """List commerce orders owned by the authenticated customer (VNPay & COD)."""
    ok_status, clean_status = _clean_optional(status)
    if (
        not valid_page(page, size)
        or not ok_status
        or (clean_status is not None and clean_status not in _ORDER_STATUSES)
    ):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "orders"))

    result = await ctx.deps.clients.commerce.list_orders(page, size, clean_status)
    return ctx.deps.record(
        project_page(result, "orders", lambda item: _project_order_summary(item, ctx))
    )


async def get_order_details(ctx: RunContext[HomeCareContext], order_ref: str) -> str:
    """Read safe order details (excluding raw IDs and personal shipping PII)."""
    order_id = ctx.deps.refs.resolve(
        order_ref, ResourceType.ORDER, ctx.deps.refs.actor_id
    )
    if order_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "order_details"))

    result = await ctx.deps.clients.commerce.get_order(order_id)

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise TypeError("invalid order")
        raw_lines = item.get("lines")
        projected_lines: list[dict[str, Any]] | None = None
        if isinstance(raw_lines, list):
            projected_lines = [
                {
                    "productName": optional_text(line.get("productName")),
                    "quantity": optional_int(line.get("quantity")),
                    "unitPrice": optional_int(line.get("unitPrice")),
                    "lineTotal": optional_int(line.get("lineTotal")),
                    "fulfillmentStatus": optional_text(line.get("fulfillmentStatus")),
                    "deliveredQuantity": optional_int(line.get("deliveredQuantity")),
                }
                for line in raw_lines[:20]
                if isinstance(line, dict)
            ]
        return {
            "status": optional_text(item.get("status")),
            "paymentMethod": optional_text(item.get("paymentMethod")),
            "paymentStatus": optional_text(item.get("paymentStatus")),
            "totalAmount": optional_int(item.get("totalAmount")),
            "dispatchedAt": optional_text(item.get("dispatchedAt")),
            "codCollectedAmount": optional_int(item.get("codCollectedAmount")),
            "codCollectedAt": optional_text(item.get("codCollectedAt")),
            "deliveryFailureReason": optional_text(item.get("deliveryFailureReason")),
            "deliveryFailureCondition": optional_text(
                item.get("deliveryFailureCondition")
            ),
            "createdAt": optional_text(item.get("createdAt")),
            "updatedAt": optional_text(item.get("updatedAt")),
            "orderLines": projected_lines,
        }

    return ctx.deps.record(project_one(result, "order_details", project))


async def list_order_returns(
    ctx: RunContext[HomeCareContext],
    order_ref: str,
    page: int = 1,
    size: int = 20,
) -> str:
    """List return and manual refund records for a customer-owned order."""
    order_id = ctx.deps.refs.resolve(
        order_ref, ResourceType.ORDER, ctx.deps.refs.actor_id
    )
    if order_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "order_returns"))
    if not valid_page(page, size):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "order_returns"))

    result = await ctx.deps.clients.commerce.list_order_returns(order_id, page, size)

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise TypeError("invalid return")
        return {
            "ref": ctx.deps.refs.issue(
                ResourceType.ORDER_RETURN, UUID(text(item["id"]))
            ),
            "productName": optional_text(item.get("productName")),
            "returnType": optional_text(item.get("returnType")),
            "quantity": optional_int(item.get("quantity")),
            "reason": optional_text(item.get("reason")),
            "status": optional_text(item.get("status")),
            "receivedAt": optional_text(item.get("receivedAt")),
            "receivedCondition": optional_text(item.get("receivedCondition")),
            "refundAmount": optional_int(item.get("refundAmount")),
            "refundStatus": optional_text(item.get("refundStatus")),
            "refundMethod": optional_text(item.get("refundMethod")),
            "refundReference": optional_text(item.get("refundReference")),
            "completedAt": optional_text(item.get("completedAt")),
            "createdAt": optional_text(item.get("createdAt")),
        }

    return ctx.deps.record(project_page(result, "order_returns", project))


COMMERCE_TOOLS = [
    search_products,
    check_part_compatibility,
    list_my_orders,
    get_order_details,
    list_order_returns,
]
