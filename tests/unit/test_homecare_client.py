import pytest
from httpx import AsyncClient, MockTransport, Request, Response

from homecare_ai.clients.homecare import HomeCareClients
from homecare_ai.clients.homecare.client import HomeCareClient, ReadStatus


@pytest.mark.asyncio
async def test_homecare_client_maps_verified_api_envelope() -> None:
    async def respond(request: Request) -> Response:
        assert request.url.path == "/api/v1/devices"
        return Response(200, json={"success": True, "data": {"items": []}})

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        result = await HomeCareClient(http).get("/api/v1/devices")

    assert result.status is ReadStatus.OK
    assert result.data == {"items": []}


@pytest.mark.asyncio
async def test_homecare_client_rejects_non_api_paths_without_request() -> None:
    async def fail_if_requested(request: Request) -> Response:
        raise AssertionError(f"unexpected request: {request.url}")

    async with AsyncClient(
        transport=MockTransport(fail_if_requested), base_url="https://gateway.test"
    ) as http:
        result = await HomeCareClient(http).get("https://evil.test/steal")

    assert result.status is ReadStatus.INVALID


@pytest.mark.asyncio
async def test_household_client_rejects_inconsistent_page_dto() -> None:
    async def respond(request: Request) -> Response:
        return Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [],
                    "pagination": {
                        "page": 2,
                        "size": 20,
                        "totalItems": 0,
                        "totalPages": 0,
                    },
                },
            },
        )

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        clients = HomeCareClients(HomeCareClient(http))
        result = await clients.household.list_devices(1, 20, None)

    assert result.status is ReadStatus.UNAVAILABLE


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/devices?status=ACTIVE",
        "/api/v1/devices#frag",
        "/api/v1/devices/%2e%2e/admin",
    ],
)
async def test_homecare_client_rejects_query_fragment_and_encoded_dot_paths(
    path: str,
) -> None:
    async def fail_if_requested(request: Request) -> Response:
        raise AssertionError(f"unexpected request: {request.url}")

    async with AsyncClient(
        transport=MockTransport(fail_if_requested), base_url="https://gateway.test"
    ) as http:
        result = await HomeCareClient(http).get(path)

    assert result.status is ReadStatus.INVALID


@pytest.mark.asyncio
async def test_allow_missing_maps_404_to_empty_and_403_to_inaccessible() -> None:
    async def respond(request: Request) -> Response:
        if request.url.path.endswith("/review"):
            return Response(404)
        return Response(403)

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        client = HomeCareClient(http)
        missing = await client.get(
            f"/api/v1/bookings/{'0' * 8}-{'0' * 4}-{'0' * 4}-{'0' * 4}-{'0' * 12}/review",
            allow_missing=True,
        )
        forbidden = await client.get(
            f"/api/v1/bookings/{'0' * 8}-{'0' * 4}-{'0' * 4}-{'0' * 4}-{'0' * 12}",
            allow_missing=True,
        )

    assert missing.status is ReadStatus.EMPTY
    assert forbidden.status is ReadStatus.INACCESSIBLE


@pytest.mark.asyncio
async def test_transient_retry_on_503_and_429_but_not_403() -> None:
    attempts = 0

    async def respond(request: Request) -> Response:
        nonlocal attempts
        attempts += 1
        if request.url.path.endswith("/devices") and attempts == 1:
            return Response(503, headers={"X-Correlation-Id": "corr-retry"})
        if request.url.path.endswith("/devices") and attempts == 2:
            return Response(429, headers={"Retry-After": "0"})
        if request.url.path.endswith("/devices"):
            return Response(
                200,
                json={"success": True, "traceId": "corr-ok", "data": {"items": []}},
            )
        return Response(403)

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        client = HomeCareClient(http, read_limit=10)
        ok = await client.get("/api/v1/devices")
        denied = await client.get("/api/v1/bookings")

    assert ok.status is ReadStatus.OK
    assert ok.retries == 2
    assert ok.trace_id == "corr-ok"
    assert denied.status is ReadStatus.INACCESSIBLE
    assert denied.retries == 0
    assert client.calls == 4
