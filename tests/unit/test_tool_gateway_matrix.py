"""21 tools x 9 states contract matrix and ToolGateway middleware invariants."""

from __future__ import annotations

import asyncio
import json
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.cancellation import CancellationToken, RunCancelledError
from homecare_ai.clients.homecare import ConfirmedArea, HomeCareClient, HomeCareClients
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.clients.homecare.gateway import (
    ToolGateway,
    UpstreamCircuitBreaker,
    safe_enum_label,
)
from homecare_ai.tools.references import ReferenceRegistry, ResourceType
from homecare_ai.tools.toolsets import build_toolsets

_ALL_TOOLS = build_toolsets()["all_reads"].tools
_TOOL_NAMES = list(_ALL_TOOLS.keys())
assert len(_TOOL_NAMES) == 21

_DIMENSIONS = (
    "ok",
    "empty",
    "401",
    "403",
    "404",
    "429",
    "500",
    "timeout",
    "malformed_schema",
)

# Tool argument builders using opaque refs registered in ReferenceRegistry.
_PAGE_TOOLS = frozenset(
    {
        "get_my_devices",
        "get_care_history",
        "check_warranty",
        "get_maintenance_schedules",
        "search_services",
        "list_service_requests",
        "list_bookings",
        "search_products",
        "list_my_orders",
        "list_order_returns",
    }
)
_LIST_TOOLS = frozenset(
    {
        "find_eligible_providers",
        "list_quotations",
        "list_revised_quotations",
    }
)


class _DummyRunCtx:
    def __init__(self, deps: HomeCareContext) -> None:
        self.deps = deps


def _make_tool_args(tool_name: str, refs: ReferenceRegistry) -> dict[str, Any]:
    dev_ref = refs.issue(ResourceType.DEVICE, uuid4())
    req_ref = refs.issue(ResourceType.SERVICE_REQUEST, uuid4())
    bk_ref = refs.issue(ResourceType.BOOKING, uuid4())
    ord_ref = refs.issue(ResourceType.ORDER, uuid4())
    prd_ref = refs.issue(ResourceType.PRODUCT, uuid4())
    mapping: dict[str, dict[str, Any]] = {
        "get_my_devices": {},
        "get_device_details": {"device_ref": dev_ref},
        "get_care_history": {"device_ref": dev_ref},
        "check_warranty": {"device_ref": dev_ref},
        "get_maintenance_schedules": {"device_ref": dev_ref},
        "search_services": {"query": "máy lạnh"},
        "find_eligible_providers": {"category": "AC_REPAIR"},
        "list_service_requests": {},
        "get_service_request": {"request_ref": req_ref},
        "list_quotations": {"request_ref": req_ref},
        "list_bookings": {},
        "get_booking": {"booking_ref": bk_ref},
        "list_revised_quotations": {"booking_ref": bk_ref},
        "get_payment_summary": {"booking_ref": bk_ref},
        "check_review_eligibility": {"booking_ref": bk_ref},
        "get_service_review": {"booking_ref": bk_ref},
        "search_products": {"q": "lõi lọc"},
        "check_part_compatibility": {
            "product_ref": prd_ref,
            "device_type": "AIR_CONDITIONER",
            "device_brand": "Daikin",
            "device_model": "FTKC",
        },
        "list_my_orders": {},
        "get_order_details": {"order_ref": ord_ref},
        "list_order_returns": {"order_ref": ord_ref},
    }
    return mapping[tool_name]


def _ok_payload_for_tool(tool_name: str) -> dict[str, Any]:
    item_id = str(uuid4())
    provider_id = str(uuid4())
    sample_item: dict[str, Any] = {
        "id": item_id,
        "serviceOfferingId": item_id,
        "providerId": provider_id,
        "providerName": "Demo Provider",
        "serviceName": "Vệ sinh máy lạnh",
        "name": "Demo",
        "category": "AC_REPAIR",
        "active": True,
        "publicationStatus": "PUBLISHED",
        "priceType": "FIXED",
        "basePrice": 200000,
        "priceVersion": 1,
        "version": "1" if tool_name == "check_part_compatibility" else 1,
        "status": "ACTIVE",
        "currency": "VND",
        "itemsTotal": 250000,
        "inspectionFeePaid": 0,
        "inspectionFeeCredit": 0,
        "totalDueAfterCredit": 250000,
        "expected": 250000,
        "collected": 0,
        "refunded": 0,
        "outstanding": 250000,
        "entries": [],
        "rating": 5,
        "comment": "Tốt",
        "eligible": True,
        "compatible": True,
    }
    if tool_name in _PAGE_TOOLS:
        return {
            "success": True,
            "data": {
                "items": [sample_item],
                "pagination": {
                    "page": 1,
                    "size": 20,
                    "totalItems": 1,
                    "totalPages": 1,
                },
            },
        }
    if tool_name in _LIST_TOOLS:
        return {
            "success": True,
            "data": [sample_item],
        }
    return {
        "success": True,
        "data": sample_item,
    }


def _empty_payload_for_tool(tool_name: str) -> dict[str, Any]:
    if tool_name in _PAGE_TOOLS:
        return {
            "success": True,
            "data": {
                "items": [],
                "pagination": {
                    "page": 1,
                    "size": 20,
                    "totalItems": 0,
                    "totalPages": 0,
                },
            },
        }
    if tool_name in _LIST_TOOLS:
        return {"success": True, "data": []}
    return {"success": True, "data": None}


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _TOOL_NAMES)
@pytest.mark.parametrize("dimension", _DIMENSIONS)
async def test_21_tools_x_9_states_contract_matrix(
    tool_name: str, dimension: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if dimension == "ok":
            return httpx.Response(200, json=_ok_payload_for_tool(tool_name))
        if dimension == "empty":
            if tool_name in _PAGE_TOOLS or tool_name in _LIST_TOOLS:
                return httpx.Response(200, json=_empty_payload_for_tool(tool_name))
            return httpx.Response(404, json={"success": False})
        if dimension == "401":
            return httpx.Response(401, json={"success": False})
        if dimension == "403":
            return httpx.Response(403, json={"success": False})
        if dimension == "404":
            return httpx.Response(404, json={"success": False})
        if dimension == "429":
            return httpx.Response(429, json={"success": False})
        if dimension == "500":
            return httpx.Response(500, json={"success": False})
        if dimension == "timeout":
            raise httpx.ReadTimeout("simulated upstream timeout")
        # malformed_schema
        return httpx.Response(200, content=b"{not-valid-json")

    gateway = ToolGateway(
        read_limit=16,
        max_read_only_retries=0,  # fast deterministic matrix run
        timeout_seconds=1.0,
    )
    async with httpx.AsyncClient(
        base_url="http://gateway.test", transport=httpx.MockTransport(handler)
    ) as http_client:
        transport = HomeCareClient(http_client, gateway=gateway)
        refs = ReferenceRegistry("actor-1")
        ctx = HomeCareContext(
            HomeCareClients(transport),
            refs,
            confirmed_area=ConfirmedArea(province_code="79", ward_code="26734"),
        )
        args = _make_tool_args(tool_name, refs)
        tool = _ALL_TOOLS[tool_name]
        raw_out = await tool.function(cast(Any, _DummyRunCtx(ctx)), **args)
        parsed = json.loads(raw_out)
        status = parsed["status"]

    if dimension == "ok":
        assert status == ReadStatus.OK.value
    elif dimension == "empty":
        assert status in {ReadStatus.EMPTY.value, ReadStatus.INACCESSIBLE.value}
    elif dimension == "401":
        assert status == ReadStatus.REAUTH_REQUIRED.value
    elif dimension == "403":
        assert status == ReadStatus.INACCESSIBLE.value
    elif dimension == "404":
        assert status in {ReadStatus.INACCESSIBLE.value, ReadStatus.EMPTY.value}
    elif dimension in {"429", "500", "timeout", "malformed_schema"}:
        assert status == ReadStatus.UNAVAILABLE.value


@pytest.mark.asyncio
async def test_circuit_breaker_counts_one_failure_per_logical_call_and_ignores_4xx_validation_cancel() -> (
    None
):
    cb = UpstreamCircuitBreaker(failure_threshold=2, recovery_timeout_seconds=60.0)
    gw = ToolGateway(
        read_limit=50, max_read_only_retries=2, timeout_seconds=1.0, circuit_breaker=cb
    )
    attempts = 0

    async def always_503(
        path: str, params: dict[str, str | int] | None, timeout: float
    ) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    # 1 logical call retries 2 times (3 attempts total), but increments CB by ONLY 1!
    r1 = await gw.execute_backend_get(always_503, "/api/v1/orders")
    assert r1.status is ReadStatus.UNAVAILABLE
    assert attempts == 3
    assert cb.failure_count("commerce") == 1
    assert cb.state("commerce") == "CLOSED"

    # Input validation error and 4xx (400/401/403/404) MUST NOT increment CB!
    bad = await gw.execute_backend_get(always_503, "/not-api-v1")
    assert bad.status is ReadStatus.INVALID
    assert cb.failure_count("gateway") == 0

    async def return_403(
        path: str, params: dict[str, str | int] | None, timeout: float
    ) -> httpx.Response:
        return httpx.Response(403)

    r403 = await gw.execute_backend_get(return_403, "/api/v1/orders")
    assert r403.status is ReadStatus.INACCESSIBLE
    assert cb.failure_count("commerce") == 0  # 403 is not an upstream failure

    # CancelledError MUST NOT increment CB!
    token = CancellationToken(run_id=uuid4(), worker_id="w1", lease_epoch=1)
    token.trigger("cancelled")
    gw.bind_execution_context(cancel_token=token)
    with pytest.raises(RunCancelledError):
        await gw.execute_backend_get(always_503, "/api/v1/orders")
    assert cb.failure_count("commerce") == 0

    # Unbind cancel, trip commerce CB after 2 logical failures; household stays CLOSED (isolated)!
    gw.bind_execution_context(cancel_token=None)
    await gw.execute_backend_get(always_503, "/api/v1/orders")
    await gw.execute_backend_get(always_503, "/api/v1/orders")
    assert cb.state("commerce") == "OPEN"
    assert cb.state("household") == "CLOSED"

    # Unknown backend enum fallback never crashes or leaks unlabelled state
    assert safe_enum_label("FUTURE_STATUS", {"PAID": "Đã thanh toán"}) == (
        "Khác (FUTURE_STATUS)"
    )
    assert safe_enum_label("paid", {"PAID": "Đã thanh toán"}) == "Đã thanh toán"

    # Single tool timeout returns tool-level UNAVAILABLE without raising RunCancelledError
    async def slow_adapter(
        path: str, params: dict[str, str | int] | None, timeout: float
    ) -> httpx.Response:
        await asyncio.sleep(0.5)
        return httpx.Response(200, json={"success": True, "data": {}})

    fast_gw = ToolGateway(read_limit=10, max_read_only_retries=0, timeout_seconds=0.05)
    t_res = await fast_gw.execute_backend_get(slow_adapter, "/api/v1/devices")
    assert t_res.status is ReadStatus.UNAVAILABLE


@pytest.mark.asyncio
async def test_half_open_circuit_breaker_allows_single_probe_only() -> None:
    cb = UpstreamCircuitBreaker(failure_threshold=1, recovery_timeout_seconds=1.0)
    cb.record_upstream_failure("booking")
    assert cb.state("booking") == "OPEN"
    # Force recovery window elapsed -> HALF_OPEN
    cb._opened_at["booking"] -= 2.0
    assert cb.state("booking") == "HALF_OPEN"
    assert cb.allow("booking") is True
    # Second concurrent caller must be rejected while first probe is in flight
    assert cb.allow("booking") is False
    # Releasing probe allows another probe
    cb.release_probe("booking")
    assert cb.allow("booking") is True
    cb.record_success("booking")
    assert cb.state("booking") == "CLOSED"


@pytest.mark.asyncio
async def test_web_search_enforces_read_limit() -> None:
    gw = ToolGateway(read_limit=1)

    async def _ok() -> str:
        return "result"

    first = await gw.execute_web_search(_ok)
    second = await gw.execute_web_search(_ok)
    assert first.status is ReadStatus.OK
    assert second.status is ReadStatus.UNAVAILABLE


@pytest.mark.asyncio
async def test_web_search_unexpected_error_releases_half_open_probe() -> None:
    cb = UpstreamCircuitBreaker(failure_threshold=1, recovery_timeout_seconds=1.0)
    cb.record_upstream_failure("web_search")
    cb._opened_at["web_search"] -= 2.0
    gw = ToolGateway(read_limit=4, circuit_breaker=cb)

    async def _boom() -> str:
        raise ValueError("unexpected parser bug")

    async def _ok() -> str:
        return "recovered"

    with pytest.raises(ValueError, match="unexpected parser bug"):
        await gw.execute_web_search(_boom)
    # Probe slot must be released so next call can probe and close the breaker
    res = await gw.execute_web_search(_ok)
    assert res.status is ReadStatus.OK
    assert cb.state("web_search") == "CLOSED"


def test_homecare_client_rejects_gateway_with_conflicting_settings() -> None:
    gw = ToolGateway(read_limit=4)
    http = httpx.AsyncClient(base_url="http://gateway.local")
    with pytest.raises(ValueError, match="custom gateway"):
        HomeCareClient(http, read_limit=8, gateway=gw)
    with pytest.raises(ValueError, match="custom gateway"):
        HomeCareClient(http, timeout_seconds=5.0, gateway=gw)
    # Passing only gateway succeeds
    client = HomeCareClient(http, gateway=gw)
    assert client.gateway is gw


def test_estimate_cost_usd_preserves_sub_micro_dollar_precision() -> None:
    from homecare_ai.metrics import estimate_cost_usd

    cost = estimate_cost_usd(1, 1, "gemini-2.0-flash")
    assert cost > 0.0
    assert cost == pytest.approx(5e-7)
