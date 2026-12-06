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
