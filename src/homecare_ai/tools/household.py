"""Model-facing device, care-history, and warranty reads."""

from typing import Any
from uuid import UUID

from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.evidence import (
    ReadResult,
    optional_text,
    project_one,
    project_page,
    text,
)
from homecare_ai.tools.references import ResourceType


def _device(item: Any, ctx: RunContext[HomeCareContext]) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TypeError("invalid device")
    return {
        "ref": ctx.deps.refs.issue(ResourceType.DEVICE, UUID(text(item["id"]))),
        "name": text(item.get("name")),
        "deviceType": optional_text(item.get("deviceType") or item.get("type")),
        "status": optional_text(item.get("status")),
    }


async def get_my_devices(
    ctx: RunContext[HomeCareContext],
    page: int = 1,
    size: int = 20,
    status: str | None = None,
) -> str:
    """List devices owned by the authenticated customer."""
    if not _valid_page(page, size) or status not in {None, "ACTIVE", "ARCHIVED", "ALL"}:
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "devices"))
    result = await ctx.deps.clients.household.list_devices(page, size, status)
    return ctx.deps.record(
        project_page(result, "devices", lambda item: _device(item, ctx))
    )


async def get_device_details(ctx: RunContext[HomeCareContext], device_ref: str) -> str:
    """Read safe details for a device selected from this run's owned list."""
    resource_id = ctx.deps.refs.resolve(
        device_ref, ResourceType.DEVICE, ctx.deps.refs.actor_id
    )
    if resource_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "device_details"))

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise TypeError("invalid device")
        return {
            "name": text(item.get("name")),
            "deviceType": optional_text(item.get("deviceType") or item.get("type")),
            "status": optional_text(item.get("status")),
            "brand": optional_text(item.get("brand")),
            "model": optional_text(item.get("model")),
        }

    result = await ctx.deps.clients.household.get_device(resource_id)
    return ctx.deps.record(project_one(result, "device_details", project))


async def get_care_history(
    ctx: RunContext[HomeCareContext],
    device_ref: str,
    page: int = 1,
    size: int = 20,
) -> str:
    """Read recorded care events for a customer-owned device."""
    return await _device_records(ctx, device_ref, page, size, warranties=False)


async def check_warranty(
    ctx: RunContext[HomeCareContext],
    device_ref: str,
    page: int = 1,
    size: int = 20,
) -> str:
    """Read warranty records; these do not establish claim acceptance."""
    return await _device_records(ctx, device_ref, page, size, warranties=True)


async def _device_records(
    ctx: RunContext[HomeCareContext],
    device_ref: str,
    page: int,
    size: int,
    *,
    warranties: bool,
) -> str:
    operation = "warranties" if warranties else "care_history"
    resource_id = ctx.deps.refs.resolve(
        device_ref, ResourceType.DEVICE, ctx.deps.refs.actor_id
    )
    if resource_id is None:
        return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, operation))
    if not _valid_page(page, size):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, operation))
    request = (
        ctx.deps.clients.household.list_warranties
        if warranties
        else ctx.deps.clients.household.list_care_history
    )
    result = await request(resource_id, page, size)

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise TypeError("invalid record")
        if warranties:
            return {
                "warrantyCategory": optional_text(item.get("warrantyCategory")),
                "warrantyIssuer": optional_text(item.get("warrantyIssuer")),
                "status": optional_text(item.get("status")),
                "verificationStatus": optional_text(item.get("verificationStatus")),
                "validityStatus": optional_text(item.get("validityStatus")),
                "startsOn": optional_text(
                    item.get("startsOn") or item.get("startDate")
                ),
                "endsOn": optional_text(item.get("endsOn") or item.get("endDate")),
            }
        return {
            "kind": optional_text(item.get("kind") or item.get("careType")),
            "title": optional_text(item.get("title")),
            "occurredAt": optional_text(
                item.get("occurredAt") or item.get("performedAt")
            ),
        }

    return ctx.deps.record(project_page(result, operation, project))


def _valid_page(page: int, size: int) -> bool:
    return (
        isinstance(page, int)
        and not isinstance(page, bool)
        and page >= 1
        and isinstance(size, int)
        and not isinstance(size, bool)
        and 1 <= size <= 100
    )


DEVICE_TOOLS = [get_my_devices, get_device_details, get_care_history, check_warranty]
