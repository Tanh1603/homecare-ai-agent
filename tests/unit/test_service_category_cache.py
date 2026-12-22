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


@pytest.mark.asyncio
async def test_search_services_broadens_to_category_when_query_returns_empty() -> None:
    from types import SimpleNamespace
    from typing import cast

    from pydantic_ai import RunContext

    from homecare_ai.agents.context import HomeCareContext
    from homecare_ai.clients.homecare import HomeCareClients
    from homecare_ai.tools.provider import search_services
    from homecare_ai.tools.references import ReferenceRegistry

    seen_params: list[tuple[str | None, str | None]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        cat = request.url.params.get("category")
        q = request.url.params.get("q")
        seen_params.append((cat, q))
        if q is not None:
            return httpx.Response(
                200,
                json={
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
                },
            )
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [
                        {
                            "id": "11111111-1111-4111-8111-111111111111",
                            "providerId": "22222222-2222-4222-8222-222222222222",
                            "providerName": "Điện Lạnh Demo",
                            "name": "Vệ sinh máy lạnh treo tường",
                            "category": "AC_CLEANING_MAINTENANCE",
                            "priceType": "FIXED",
                            "basePrice": 250000,
                            "priceVersion": 1,
                            "active": True,
                            "publicationStatus": "PUBLISHED",
                        }
                    ],
                    "pagination": {
                        "page": 1,
                        "size": 20,
                        "totalItems": 1,
                        "totalPages": 1,
                    },
                },
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        clients = HomeCareClients(HomeCareClient(http))
        ctx = HomeCareContext(
            clients,
            ReferenceRegistry("actor-1"),
            active_category_codes=frozenset({"AC_CLEANING_MAINTENANCE"}),
        )
        run_ctx = cast(RunContext[HomeCareContext], SimpleNamespace(deps=ctx))
        raw = await search_services(
            run_ctx,
            category="AC_CLEANING_MAINTENANCE",
            query="ve sinh may lanh treo tuong 1 HP",
        )
        assert "Vệ sinh máy lạnh treo tường" in raw
        assert seen_params == [
            ("AC_CLEANING_MAINTENANCE", "ve sinh may lanh treo tuong 1 HP"),
            ("AC_CLEANING_MAINTENANCE", None),
        ]


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("AC_CLEANING", True),
        ("24H_REPAIR", True),
        ("3D_PRINTING", True),
        ("A", False),
        ("A" * 50, True),
        ("A" * 51, False),
        ("ve sinh may lanh", False),
    ],
)
def test_category_code_regex_matches_backend_contract(
    code: str, expected: bool
) -> None:
    from homecare_ai.tools.provider import _CATEGORY_CODE_RE

    assert bool(_CATEGORY_CODE_RE.fullmatch(code)) is expected


@pytest.mark.asyncio
async def test_active_codes_membership_guard_and_fallback() -> None:
    import json
    from types import SimpleNamespace
    from typing import cast

    from pydantic_ai import RunContext

    from homecare_ai.agents.context import HomeCareContext
    from homecare_ai.clients.homecare import HomeCareClients
    from homecare_ai.tools.provider import find_eligible_providers, search_services
    from homecare_ai.tools.references import ReferenceRegistry

    seen: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(
            200,
            json={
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
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)),
            ReferenceRegistry("customer-1"),
            active_category_codes=frozenset({"AC_CLEANING_MAINTENANCE", "24H_REPAIR"}),
        )
        ctx = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))

        # FAKE_CATEGORY passes regex but fails active membership check (0 HTTP calls)
        assert (
            json.loads(await search_services(ctx, category="FAKE_CATEGORY"))["status"]
            == ReadStatus.INVALID.value
        )
        assert (
            json.loads(await find_eligible_providers(ctx, "FAKE_CATEGORY"))["status"]
            == ReadStatus.INVALID.value
        )
        assert seen == []

        # Valid numeric-prefixed active category passes through
        assert (
            json.loads(await search_services(ctx, category="24H_REPAIR"))["status"]
            == ReadStatus.EMPTY.value
        )
        assert len(seen) == 1

        # When cache is unavailable (active_category_codes=None), fallback stays regex-checked
        deps.active_category_codes = None
        assert (
            json.loads(await search_services(ctx, category="FAKE_CATEGORY"))["status"]
            == ReadStatus.EMPTY.value
        )
        assert len(seen) == 2


@pytest.mark.asyncio
async def test_cache_active_codes_is_none_on_failure_and_set_on_success() -> None:
    clock = _FakeClock(0.0)

    async def handler(call_no: int) -> GatewayResult[list[dict[str, Any]]]:
        if call_no == 1:
            return GatewayResult(ReadStatus.UNAVAILABLE)
        return _ok([{"code": "24H_REPAIR", "name": "Sửa chữa 24h", "active": True}])

    stub: Any = _StubProvider(handler)
    cache = ServiceCategoryCache(
        ttl_seconds=300.0, failure_ttl_seconds=30.0, clock=clock
    )
    assert cache.active_codes is None

    assert await cache.get_instructions(stub) == ""
    assert cache.active_codes is None

    clock.now += 31.0
    text = await cache.get_instructions(stub)
    assert cache.active_codes == frozenset({"24H_REPAIR"})
    assert "without diacritics" in text
    assert "mixed Vietnamese-English" in text
    assert "synonyms" in text
    assert "vague or ambiguous" in text
    assert "24H_REPAIR" in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "phrase",
    [
        "ve sinh may lanh",
        "aircon cleaning",
        "bao duong dieu hoa",
        "tim tho fix may giat",
        "máy lạnh không mát",
        "24h repair",
    ],
)
async def test_multilingual_queries_accepted_and_rejected_as_category(
    phrase: str,
) -> None:
    import json
    from types import SimpleNamespace
    from typing import cast

    from pydantic_ai import RunContext

    from homecare_ai.agents.context import HomeCareContext
    from homecare_ai.clients.homecare import HomeCareClients
    from homecare_ai.tools.provider import search_services
    from homecare_ai.tools.references import ReferenceRegistry

    seen_q: list[str | None] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen_q.append(request.url.params.get("q"))
        return httpx.Response(
            200,
            json={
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
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        ctx = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))

        # Passing free-text phrase as `category` is rejected before HTTP
        assert (
            json.loads(await search_services(ctx, category=phrase))["status"]
            == ReadStatus.INVALID.value
        )
        assert seen_q == []

        # Passing it as `query` trims and forwards cleanly
        assert (
            json.loads(await search_services(ctx, query=f"  {phrase}  "))["status"]
            == ReadStatus.EMPTY.value
        )
        assert seen_q == [phrase]
