import json
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.booking import get_booking
from homecare_ai.tools.household import get_my_devices
from homecare_ai.tools.references import ReferenceRegistry, ResourceType


@pytest.mark.asyncio
async def test_device_tool_projects_java_id_to_run_local_reference() -> None:
    device_id = uuid4()

    async def respond(request: Request) -> Response:
        assert request.url.path == "/api/v1/devices"
        return Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [
                        {
                            "id": str(device_id),
                            "name": "Living room AC",
                            "deviceType": "AIR_CONDITIONER",
                            "status": "ACTIVE",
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

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        tool_context = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))
        tool_output = await get_my_devices(tool_context)

    payload = json.loads(tool_output)
    item = payload["items"][0]
    assert "id" not in item
    assert item["ref"] != str(device_id)
    assert str(device_id) not in tool_output
    assert payload["evidence_ref"] in deps.evidence
    assert (
        deps.refs.resolve(item["ref"], ResourceType.DEVICE, "customer-1") == device_id
    )


@pytest.mark.asyncio
async def test_unknown_booking_reference_does_not_call_java() -> None:
    async def fail_if_requested(request: Request) -> Response:
        raise AssertionError(f"unexpected request: {request.url}")

    async with AsyncClient(
        transport=MockTransport(fail_if_requested), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        tool_context = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))
        tool_output = await get_booking(tool_context, "made-up-ref")

    payload = json.loads(tool_output)
    assert payload["status"] == ReadStatus.INACCESSIBLE.value
    assert payload["evidence_ref"] in deps.evidence
    assert deps.calls == 0
