import json
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.outputs import ReplyPlan, render_reply
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.booking import (
    get_booking,
    list_bookings,
    list_quotations,
    list_service_requests,
)
from homecare_ai.tools.evidence import ReadResult
from homecare_ai.tools.household import get_my_devices
from homecare_ai.tools.provider import find_eligible_providers, search_services
from homecare_ai.tools.references import ReferenceRegistry, ResourceType


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "http_status,expected", [(200, ReadStatus.EMPTY), (503, ReadStatus.UNAVAILABLE)]
)
async def test_qa54_empty_devices_vs_outage(
    http_status: int, expected: ReadStatus
) -> None:
    async def respond(request: Request) -> Response:
        assert request.url.path == "/api/v1/devices"
        if http_status == 503:
            return Response(503, json={"success": False})
        return Response(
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

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("A0")
        )
        context = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))
        payload = json.loads(await get_my_devices(context))
    assert payload["status"] == expected.value
    assert not payload.get("items")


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


@pytest.mark.asyncio
async def test_list_quotations_projects_list_response_with_opaque_refs() -> None:
    request_id = uuid4()
    quote_id = uuid4()

    async def respond(request: Request) -> Response:
        if request.url.path == "/api/v1/service-requests":
            return Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "items": [{"id": str(request_id), "status": "QUOTED"}],
                        "pagination": {
                            "page": 1,
                            "size": 20,
                            "totalItems": 1,
                            "totalPages": 1,
                        },
                    },
                },
            )
        assert request.url.path == f"/api/v1/service-requests/{request_id}/quotations"
        return Response(
            200,
            json={
                "success": True,
                "data": [
                    {
                        "id": str(quote_id),
                        "version": 1,
                        "currency": "VND",
                        "itemsTotal": 250000,
                        "inspectionFeePaid": 50000,
                        "inspectionFeeCredit": 50000,
                        "totalDueAfterCredit": 200000,
                        "status": "SENT",
                    }
                ],
            },
        )

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        tool_context = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))
        from homecare_ai.tools.booking import list_service_requests

        req_payload = json.loads(await list_service_requests(tool_context))
        req_ref = req_payload["items"][0]["ref"]
        quotes_output = await list_quotations(tool_context, req_ref)

    quotes_payload = json.loads(quotes_output)
    assert quotes_payload["status"] == ReadStatus.OK.value
    assert len(quotes_payload["items"]) == 1
    assert quotes_payload["items"][0]["totalDueAfterCredit"] == 200000
    assert str(quote_id) not in quotes_output


@pytest.mark.asyncio
async def test_whitespace_category_and_blank_status_validation() -> None:
    seen_paths: list[tuple[str, dict[str, str]]] = []

    async def respond(request: Request) -> Response:
        seen_paths.append((request.url.path, dict(request.url.params)))
        return Response(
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

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        tool_context = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))

        services_out = json.loads(
            await search_services(tool_context, category=" AC_REPAIR ")
        )
        assert services_out["status"] == ReadStatus.EMPTY.value
        assert seen_paths[-1] == (
            "/api/v1/services",
            {
                "category": "AC_REPAIR",
                "page": "1",
                "size": "20",
                "includeInactive": "false",
            },
        )

        bookings_out = json.loads(await list_bookings(tool_context, status="   "))
        assert bookings_out["status"] == ReadStatus.INVALID.value

        before_calls = len(seen_paths)
        bad_cat = json.loads(
            await search_services(tool_context, category="vệ sinh máy lạnh")
        )
        assert bad_cat["status"] == ReadStatus.INVALID.value
        bad_elig = json.loads(
            await find_eligible_providers(tool_context, "vệ sinh máy lạnh")
        )
        assert bad_elig["status"] == ReadStatus.INVALID.value
        assert len(seen_paths) == before_calls

        query_out = json.loads(
            await search_services(tool_context, query=" vệ sinh máy lạnh ")
        )
        assert query_out["status"] == ReadStatus.EMPTY.value
        assert seen_paths[-1] == (
            "/api/v1/services",
            {
                "q": "vệ sinh máy lạnh",
                "page": "1",
                "size": "20",
                "includeInactive": "false",
            },
        )
        assert (
            search_services.__doc__
            and "AC_CLEANING_MAINTENANCE" not in search_services.__doc__
            and "query" in search_services.__doc__
        )
        assert (
            find_eligible_providers.__doc__
            and "AC_CLEANING_MAINTENANCE" not in find_eligible_providers.__doc__
        )


def test_render_reply_skips_none_and_formats_nested_booking_fields() -> None:
    evidence = {
        "ev-1": ReadResult(
            status=ReadStatus.OK,
            operation="booking_details",
            items=(
                {
                    "status": "COMPLETED",
                    "technicianName": "Nguyễn Văn A",
                    "updatedAt": None,
                    "workUpdates": [
                        {"title": "Đã thay tụ điện", "occurredAt": "2026-01-01"}
                    ],
                    "existingReview": {"rating": 5},
                },
            ),
        )
    }
    reply = render_reply(ReplyPlan(kind="answer", evidence_refs=["ev-1"]), evidence)
    assert "Nguyễn Văn A" in reply.text
    assert "None" not in reply.text
    assert "Đã thay tụ điện" in reply.text
    assert "Điểm: 5" in reply.text


@pytest.mark.asyncio
async def test_null_and_zero_fees_and_provider_pricing_projection() -> None:
    req_id = uuid4()
    booking_id = uuid4()
    off_fixed = uuid4()
    off_quote = uuid4()
    prov_id = uuid4()

    async def respond(request: Request) -> Response:
        if request.url.path == "/api/v1/service-requests":
            return Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "items": [
                            {
                                "id": str(req_id),
                                "status": "AWAITING_PROVIDER",
                                "inspectionFee": None,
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
        if request.url.path == "/api/v1/bookings":
            return Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "items": [
                            {"id": str(booking_id), "status": "CONFIRMED"},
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
        return Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [
                        {
                            "id": str(off_fixed),
                            "providerId": str(prov_id),
                            "name": "Bảo dưỡng",
                            "category": "AC_REPAIR",
                            "priceType": "FIXED",
                            "basePrice": 200000,
                            "inspectionFee": 0,
                            "inspectionFeeWarning": "Miễn phí nếu sửa",
                            "priceVersion": 1,
                            "active": True,
                            "publicationStatus": "PUBLISHED",
                        },
                        {
                            "id": str(off_quote),
                            "providerId": str(prov_id),
                            "name": "Sửa bo mạch",
                            "category": "AC_REPAIR",
                            "priceType": "QUOTE_REQUIRED",
                            "basePrice": 150000,
                            "inspectionFee": None,
                            "priceVersion": 2,
                            "active": True,
                            "publicationStatus": "PUBLISHED",
                        },
                    ],
                    "pagination": {
                        "page": 1,
                        "size": 20,
                        "totalItems": 2,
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

        reqs = json.loads(await list_service_requests(tool_context))
        assert reqs["status"] == ReadStatus.OK.value
        assert reqs["items"][0]["inspectionFee"] is None

        bookings = json.loads(await list_bookings(tool_context))
        assert bookings["status"] == ReadStatus.OK.value
        assert bookings["items"][0]["quotedPrice"] is None

        services = json.loads(await search_services(tool_context))
        assert services["status"] == ReadStatus.OK.value
        fixed_item, quote_item = services["items"]
        assert fixed_item["fixedPriceVnd"] == 200000
        assert fixed_item["basePrice"] is None
        assert fixed_item["inspectionFee"] == 0
        assert fixed_item["inspectionFeeWarning"] == "Miễn phí nếu sửa"
        assert quote_item["fixedPriceVnd"] is None
        assert quote_item["basePrice"] == 150000
        assert quote_item["inspectionFee"] is None

        eligible = json.loads(await find_eligible_providers(tool_context, "AC_REPAIR"))
        assert eligible["status"] == ReadStatus.NEED_INPUT.value


def test_render_reply_clarification_tags_match_text_and_downgrades_unavailable() -> (
    None
):
    clarify = render_reply(
        ReplyPlan(
            kind="clarification",
            requested_fields=["saved_address", "preferred_window"],
        ),
        {},
    )
    assert clarify.kind == "clarification"
    assert clarify.requested_fields == ["saved_address", "preferred_window"]
    assert "địa chỉ đã lưu" in clarify.text
    assert "khung thời gian" in clarify.text

    downgraded = render_reply(
        ReplyPlan(kind="answer", evidence_refs=["ev-down"]),
        {"ev-down": ReadResult(status=ReadStatus.UNAVAILABLE, operation="bookings")},
    )
    assert downgraded.kind == "unavailable"

    with pytest.raises(ValueError, match="requires evidence"):
        render_reply(ReplyPlan(kind="no_match", evidence_refs=[]), {})

    with pytest.raises(ValueError, match="empty evidence"):
        render_reply(
            ReplyPlan(kind="no_match", evidence_refs=["ev-ok"]),
            {
                "ev-ok": ReadResult(
                    status=ReadStatus.OK,
                    operation="services",
                    items=({"name": "AC"},),
                )
            },
        )

    assert (
        render_reply(
            ReplyPlan(kind="no_match", evidence_refs=["ev-down"]),
            {
                "ev-down": ReadResult(
                    status=ReadStatus.UNAVAILABLE, operation="services"
                )
            },
        ).kind
        == "unavailable"
    )
    assert (
        render_reply(
            ReplyPlan(kind="no_match", evidence_refs=["ev-empty"]),
            {"ev-empty": ReadResult(status=ReadStatus.EMPTY, operation="services")},
        ).kind
        == "no_match"
    )
