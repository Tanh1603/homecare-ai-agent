"""Model-facing device, care-history, and warranty reads."""

from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.maintenance_planner import build_multi_device_plan
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.evidence import (
    ReadResult,
    optional_int,
    optional_text,
    project_one,
    project_page,
    text,
    valid_page,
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
    if not valid_page(page, size) or status not in {None, "ACTIVE", "ARCHIVED", "ALL"}:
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
    if not valid_page(page, size):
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


async def get_maintenance_schedules(
    ctx: RunContext[HomeCareContext],
    device_ref: str,
    page: int = 1,
    size: int = 20,
) -> str:
    """Read preventive maintenance schedules for a customer-owned device."""
    resource_id = ctx.deps.refs.resolve(
        device_ref, ResourceType.DEVICE, ctx.deps.refs.actor_id
    )
    if resource_id is None:
        return ctx.deps.record(
            ReadResult(ReadStatus.INACCESSIBLE, "maintenance_schedules")
        )
    if not valid_page(page, size):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "maintenance_schedules"))
    result = await ctx.deps.clients.household.list_maintenance_schedules(
        resource_id, page, size
    )

    def project(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise TypeError("invalid maintenance schedule")
        raw_id = optional_text(item.get("id"))
        schedule_ref = None
        if raw_id is not None:
            schedule_ref = ctx.deps.refs.issue(
                ResourceType.MAINTENANCE_SCHEDULE, UUID(raw_id)
            )
        return {
            "ref": schedule_ref,
            "deviceRef": device_ref,
            "title": optional_text(item.get("title")),
            "cadenceMonths": optional_int(item.get("cadenceMonths")),
            "dueOn": optional_text(item.get("dueOn")),
            "status": optional_text(item.get("status")),
            "reminderEnabled": bool(item.get("reminderEnabled"))
            if item.get("reminderEnabled") is not None
            else None,
            "reminderLeadTimeDays": optional_int(item.get("reminderLeadTimeDays")),
            "lastServicedAt": optional_text(item.get("lastServicedAt")),
            "completedAt": optional_text(item.get("completedAt")),
        }

    return ctx.deps.record(project_page(result, "maintenance_schedules", project))


def _project_schedule(
    item: Any, device_ref: str, ctx: RunContext[HomeCareContext]
) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    raw_id = optional_text(item.get("id"))
    schedule_ref = None
    if raw_id is not None:
        schedule_ref = ctx.deps.refs.issue(
            ResourceType.MAINTENANCE_SCHEDULE, UUID(raw_id)
        )
    return {
        "ref": schedule_ref,
        "deviceRef": device_ref,
        "title": optional_text(item.get("title")),
        "cadenceMonths": optional_int(item.get("cadenceMonths")),
        "dueOn": optional_text(item.get("dueOn")),
        "status": optional_text(item.get("status")),
    }


async def plan_multi_device_maintenance(
    ctx: RunContext[HomeCareContext],
    horizon_months: int = 6,
) -> str:
    """Build a deterministic prioritized maintenance plan across all active owned devices."""
    if not (1 <= horizon_months <= 24):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "maintenance_plan"))
    dev_res = await ctx.deps.clients.household.list_devices(1, 20, "ACTIVE")
    if dev_res.status is not ReadStatus.OK:
        return ctx.deps.record(
            ReadResult(dev_res.status, "maintenance_plan", trace_id=dev_res.trace_id)
        )
    devices_page = project_page(dev_res, "devices", lambda item: _device(item, ctx))
    devices = list(devices_page.items)
    if not devices:
        return ctx.deps.record(ReadResult(ReadStatus.EMPTY, "maintenance_plan"))

    schedules_by_device: dict[str, list[dict[str, Any]]] = {}
    last_care_by_device: dict[str, str] = {}
    for dev in devices:
        dev_ref = str(dev["ref"])
        dev_id = ctx.deps.refs.resolve(
            dev_ref, ResourceType.DEVICE, ctx.deps.refs.actor_id
        )
        if dev_id is None:
            continue
        sched_res = await ctx.deps.clients.household.list_maintenance_schedules(
            dev_id, 1, 20
        )
        if sched_res.status is ReadStatus.OK and sched_res.data is not None:
            raw_items = getattr(sched_res.data, "items", sched_res.data)
            if isinstance(raw_items, list):
                projected = [
                    p
                    for item in raw_items
                    if (p := _project_schedule(item, dev_ref, ctx)) is not None
                ]
                if projected:
                    schedules_by_device[dev_ref] = projected
                    continue
        care_res = await ctx.deps.clients.household.list_care_history(dev_id, 1, 1)
        if care_res.status is ReadStatus.OK and care_res.data is not None:
            care_items = getattr(care_res.data, "items", care_res.data)
            if (
                isinstance(care_items, list)
                and care_items
                and isinstance(care_items[0], dict)
            ):
                occ = optional_text(
                    care_items[0].get("occurredAt") or care_items[0].get("performedAt")
                )
                if occ:
                    last_care_by_device[dev_ref] = occ[:10]

    today_vn = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    plan_items = build_multi_device_plan(
        devices, schedules_by_device, today=today_vn, horizon_months=horizon_months
    )
    for item in plan_items:
        dref = str(item.get("device_ref") or "")
        if item.get("missing_information") and dref in last_care_by_device:
            item["reason"] = (
                f"Lần chăm sóc gần nhất: {last_care_by_device[dref]}. {item['reason']}"
            )
    if not plan_items:
        return ctx.deps.record(ReadResult(ReadStatus.EMPTY, "maintenance_plan"))
    return ctx.deps.record(
        ReadResult(ReadStatus.OK, "maintenance_plan", tuple(plan_items))
    )


DEVICE_TOOLS = [
    get_my_devices,
    get_device_details,
    get_care_history,
    check_warranty,
    get_maintenance_schedules,
]
