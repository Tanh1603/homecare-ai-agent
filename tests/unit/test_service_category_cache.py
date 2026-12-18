"""Unit tests for dynamic ServiceCategoryCache and prompt injection."""

import asyncio
from typing import Any

import httpx
import pytest

from homecare_ai.clients.homecare.client import GatewayResult, HomeCareClient
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.clients.homecare.provider import ProviderClient
from homecare_ai.tools.provider import ServiceCategoryCache


class _FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _ok(items: list[dict[str, Any]]) -> GatewayResult[list[dict[str, Any]]]:
    return GatewayResult(ReadStatus.OK, data=items)


class _StubProvider:
    def __init__(self, handler: Any) -> None:
        self.calls = 0
        self._handler = handler

    async def list_service_categories(self) -> GatewayResult[list[dict[str, Any]]]:
        self.calls += 1
        return await self._handler(self.calls)


@pytest.mark.asyncio
async def test_cache_reflects_add_edit_deactivate_after_ttl() -> None:
    clock = _FakeClock(100.0)
    snapshots = [
        [
            {"code": "CAT_A", "name": "Dịch vụ A", "active": True},
            {"code": "CAT_OFF", "name": "Đã tắt", "active": False},
        ],
        [
            {"code": "CAT_A", "name": "Dịch vụ A (mới)", "active": True},
            {"code": "CAT_B", "name": "Dịch vụ B", "active": True},
        ],
        [
            {"code": "CAT_A", "name": "Dịch vụ A (mới)", "active": False},
            {"code": "CAT_B", "name": "Dịch vụ B", "active": True},
        ],
    ]

    async def handler(call_no: int) -> GatewayResult[list[dict[str, Any]]]:
        return _ok(snapshots[call_no - 1])

    stub: Any = _StubProvider(handler)
    cache = ServiceCategoryCache(ttl_seconds=300.0, timeout_seconds=1.0, clock=clock)

    first = await cache.get_instructions(stub)
    assert "- CAT_A: Dịch vụ A" in first
    assert "CAT_OFF" not in first
    assert stub.calls == 1

    # Cache hit before TTL expires
    clock.now += 299.0
    assert await cache.get_instructions(stub) == first
    assert stub.calls == 1

    # Admin adds CAT_B and edits CAT_A; refreshes after TTL
    clock.now += 2.0
    second = await cache.get_instructions(stub)
    assert "- CAT_A: Dịch vụ A (mới)" in second
    assert "- CAT_B: Dịch vụ B" in second
    assert stub.calls == 2

    # Admin deactivates CAT_A; refreshes after next TTL
    clock.now += 301.0
    third = await cache.get_instructions(stub)
    assert "CAT_A" not in third
    assert "- CAT_B: Dịch vụ B" in third
    assert stub.calls == 3


@pytest.mark.asyncio
async def test_cache_coalesces_concurrent_misses() -> None:
    gate = asyncio.Event()

    async def handler(_call_no: int) -> GatewayResult[list[dict[str, Any]]]:
        await gate.wait()
        return _ok([{"code": "CAT_X", "name": "Dịch vụ X", "active": True}])

    stub: Any = _StubProvider(handler)
    cache = ServiceCategoryCache(ttl_seconds=300.0, timeout_seconds=2.0)

    tasks = [asyncio.create_task(cache.get_instructions(stub)) for _ in range(5)]
    await asyncio.sleep(0.02)
    gate.set()
    results = await asyncio.gather(*tasks)

    assert stub.calls == 1
    assert all("- CAT_X: Dịch vụ X" in r for r in results)


@pytest.mark.asyncio
async def test_cache_returns_empty_on_timeout_or_error_and_recovers() -> None:
    async def handler(call_no: int) -> GatewayResult[list[dict[str, Any]]]:
        if call_no == 1:
            await asyncio.sleep(0.2)
            return _ok([{"code": "LATE", "name": "Muộn"}])
        if call_no == 2:
            return GatewayResult(ReadStatus.UNAVAILABLE)
        return _ok([{"code": "RECOVERED", "name": "Khôi phục", "active": True}])

    clock = _FakeClock(0.0)
    stub: Any = _StubProvider(handler)
    cache = ServiceCategoryCache(
        ttl_seconds=300.0, timeout_seconds=0.03, failure_ttl_seconds=30.0, clock=clock
    )

    assert await cache.get_instructions(stub) == ""
    # Backoff prevents hammering the upstream API inside the failure TTL window
    assert await cache.get_instructions(stub) == ""
    assert stub.calls == 1

    clock.now += 31.0
    assert await cache.get_instructions(stub) == ""
    assert stub.calls == 2

    clock.now += 31.0
    assert "- RECOVERED: Khôi phục" in await cache.get_instructions(stub)
    assert stub.calls == 3


@pytest.mark.asyncio
async def test_provider_client_list_service_categories_hits_expected_endpoint() -> None:
    seen: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": [{"code": "PLUMBING", "name": "Sửa ống nước", "active": True}],
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        client = ProviderClient(HomeCareClient(http))
        res = await client.list_service_categories()
        assert res.status is ReadStatus.OK
        assert res.data and res.data[0]["code"] == "PLUMBING"
        assert seen == ["https://gateway.test/api/v1/service-categories"]
