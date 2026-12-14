"""TDD unit and security tests for Commerce, COD, Returns, and Maintenance Schedule tools."""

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
from homecare_ai.tools.commerce import (
    check_part_compatibility,
    get_order_details,
    list_my_orders,
    list_order_returns,
    search_products,
)
from homecare_ai.tools.household import get_maintenance_schedules, get_my_devices
from homecare_ai.tools.references import ReferenceRegistry, ResourceType


@pytest.mark.asyncio
async def test_maintenance_schedules_uses_opaque_device_ref_and_renders_vietnamese() -> (
    None
):
    device_id = uuid4()
    schedule_id = uuid4()

    async def respond(request: Request) -> Response:
        if request.url.path == "/api/v1/devices":
            return Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "items": [
                            {
                                "id": str(device_id),
                                "name": "Máy lạnh phòng khách",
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
        assert request.url.path == f"/api/v1/devices/{device_id}/maintenance-schedules"
        return Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [
                        {
                            "id": str(schedule_id),
                            "deviceId": str(device_id),
                            "title": "Vệ sinh định kỳ 6 tháng",
                            "cadenceMonths": 6,
                            "dueOn": "2026-12-20",
                            "status": "DUE_SOON",
                            "reminderEnabled": True,
                            "lastServicedAt": "2026-06-20T03:00:00Z",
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
        ctx = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))
        devices = json.loads(await get_my_devices(ctx))
        device_ref = devices["items"][0]["ref"]
        sched_raw = await get_maintenance_schedules(ctx, device_ref)

    payload = json.loads(sched_raw)
    assert payload["status"] == ReadStatus.OK.value
    assert str(schedule_id) not in sched_raw
    assert str(device_id) not in sched_raw
    assert payload["items"][0]["dueOn"] == "2026-12-20"
    assert payload["items"][0]["cadenceMonths"] == 6

    reply = render_reply(
        ReplyPlan(kind="answer", evidence_refs=[payload["evidence_ref"]]),
        deps.evidence,
    )
    assert "Lịch bảo dưỡng định kỳ" in reply.text
    assert "2026-12-20" in reply.text
    assert "Vệ sinh định kỳ 6 tháng" in reply.text


@pytest.mark.asyncio
async def test_search_products_and_check_part_compatibility_with_opaque_ref() -> None:
    product_id = uuid4()
    merchant_id = uuid4()

    async def respond(request: Request) -> Response:
        if request.url.path == "/api/v1/products":
            assert request.url.params.get("q") == "tụ điện"
            return Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "items": [
                            {
                                "id": str(product_id),
                                "merchantId": str(merchant_id),
                                "merchantName": "Điện Lạnh An Tâm",
                                "sku": "CAP-35UF",
                                "name": "Tụ điện máy lạnh 35uF",
                                "category": "AC",
                                "brand": "Daikin",
                                "model": "FTKB25",
                                "productType": "SPARE_PART",
                                "warrantyMonths": 6,
                                "returnWindowDays": 7,
                                "unitPrice": 180000,
                                "availableQty": 12,
                                "status": "ACTIVE",
                                "installable": False,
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
        assert request.url.path == "/api/v1/products/compatible"
        assert request.url.params.get("partProductId") == str(product_id)
        assert request.url.params.get("deviceType") == "AIR_CONDITIONER"
        return Response(
            200,
            json={
                "success": True,
                "data": {
                    "partProductId": str(product_id),
                    "status": "COMPATIBLE",
                    "source": "CATALOG_RULE",
                    "version": "v1",
                },
            },
        )

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        ctx = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))

        products_raw = await search_products(ctx, q=" tụ điện ")
        products = json.loads(products_raw)
        assert products["status"] == ReadStatus.OK.value
        assert str(product_id) not in products_raw
        assert str(merchant_id) not in products_raw
        product_ref = products["items"][0]["ref"]
        assert (
            deps.refs.resolve(product_ref, ResourceType.PRODUCT, "customer-1")
            == product_id
        )

        compat_raw = await check_part_compatibility(
            ctx, product_ref, "AIR_CONDITIONER", "Daikin", "FTKB25"
        )
        compat = json.loads(compat_raw)
        assert compat["status"] == ReadStatus.OK.value
        assert str(product_id) not in compat_raw
        assert compat["items"][0]["compatibilityStatus"] == "COMPATIBLE"

    reply = render_reply(
        ReplyPlan(kind="answer", evidence_refs=[compat["evidence_ref"]]),
        deps.evidence,
    )
    assert "Tương thích linh kiện" in reply.text
    assert "COMPATIBLE" in reply.text


@pytest.mark.asyncio
async def test_cod_order_and_manual_refund_returns_strip_pii_and_ids() -> None:
    order_id = uuid4()
    return_id = uuid4()
    merchant_id = uuid4()
    product_id = uuid4()
    line_id = uuid4()
    proof_media_id = uuid4()

    async def respond(request: Request) -> Response:
        if request.url.path == "/api/v1/orders":
            return Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "items": [
                            {
                                "id": str(order_id),
                                "buyerProfileId": "secret-buyer-profile-123",
                                "buyerName": "Nguyễn Văn Bí Mật",
                                "merchantId": str(merchant_id),
                                "shippingAddress": "123 Đường Riêng Tư, Q1",
                                "totalAmount": 900000,
                                "status": "CONFIRMED",
                                "paymentStatus": "UNPAID",
                                "paymentMethod": "COD",
                                "dispatchedAt": "2026-12-14T08:00:00Z",
                                "codCollectedAmount": None,
                                "codCollectedAt": None,
                                "createdAt": "2026-12-14T06:00:00Z",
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
        if request.url.path == f"/api/v1/orders/{order_id}":
            return Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "id": str(order_id),
                        "buyerProfileId": "secret-buyer-profile-123",
                        "buyerName": "Nguyễn Văn Bí Mật",
                        "merchantId": str(merchant_id),
                        "shippingAddress": "123 Đường Riêng Tư, Q1",
                        "totalAmount": 900000,
                        "status": "DELIVERED",
                        "paymentStatus": "PAID",
                        "paymentMethod": "COD",
                        "dispatchedAt": "2026-12-14T08:00:00Z",
                        "codCollectedAmount": 900000,
                        "codCollectedAt": "2026-12-14T09:00:00Z",
                        "lines": [
                            {
                                "id": str(line_id),
                                "productId": str(product_id),
                                "productName": "Lõi lọc RO 100G",
                                "quantity": 1,
                                "unitPrice": 900000,
                                "lineTotal": 900000,
                                "fulfillmentStatus": "DELIVERED",
                                "deliveredQuantity": 1,
                            }
                        ],
                    },
                },
            )
        assert request.url.path == f"/api/v1/orders/{order_id}/returns"
        return Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [
                        {
                            "id": str(return_id),
                            "orderId": str(order_id),
                            "orderLineId": str(line_id),
                            "productId": str(product_id),
                            "productName": "Lõi lọc RO 100G",
                            "buyerProfileId": "secret-buyer-profile-123",
                            "buyerName": "Nguyễn Văn Bí Mật",
                            "organizationId": str(merchant_id),
                            "returnType": "RETURN_REFUND",
                            "quantity": 1,
                            "reason": "Sản phẩm lỗi cảm biến",
                            "status": "REFUNDED",
                            "receivedAt": "2026-12-14T10:00:00Z",
                            "receivedCondition": "DAMAGED",
                            "refundAmount": 900000,
                            "refundReference": "BANK-REF-20261214-001",
                            "refundStatus": "REFUNDED",
                            "refundMethod": "MANUAL_BANK_TRANSFER",
                            "claimedByProfileId": "merchant-owner-secret-id",
                            "proofMediaId": str(proof_media_id),
                            "proofObjectKey": "private/proofs/secret.png",
                            "completedAt": "2026-12-14T11:00:00Z",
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
        ctx = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))

        orders_raw = await list_my_orders(ctx)
        orders = json.loads(orders_raw)
        assert orders["status"] == ReadStatus.OK.value
        assert orders["items"][0]["paymentMethod"] == "COD"
        assert orders["items"][0]["paymentStatus"] == "UNPAID"
        order_ref = orders["items"][0]["ref"]

        details_raw = await get_order_details(ctx, order_ref)
        details = json.loads(details_raw)
        assert details["status"] == ReadStatus.OK.value
        assert details["items"][0]["codCollectedAmount"] == 900000

        returns_raw = await list_order_returns(ctx, order_ref)
        returns = json.loads(returns_raw)
        assert returns["status"] == ReadStatus.OK.value
        assert returns["items"][0]["refundStatus"] == "REFUNDED"
        assert returns["items"][0]["refundReference"] == "BANK-REF-20261214-001"
        assert returns["items"][0]["receivedCondition"] == "DAMAGED"

    # Security: zero raw UUIDs, zero buyer/staff PII, zero private proof keys leak
    for blob in (orders_raw, details_raw, returns_raw):
        for forbidden in (
            str(order_id),
            str(return_id),
            str(merchant_id),
            str(product_id),
            str(line_id),
            str(proof_media_id),
            "secret-buyer-profile-123",
            "Nguyễn Văn Bí Mật",
            "123 Đường Riêng Tư",
            "merchant-owner-secret-id",
            "private/proofs/secret.png",
        ):
            assert forbidden not in blob

    reply = render_reply(
        ReplyPlan(
            kind="answer",
            evidence_refs=[details["evidence_ref"], returns["evidence_ref"]],
        ),
        deps.evidence,
    )
    assert "Chi tiết đơn hàng" in reply.text
    assert "Yêu cầu trả hàng & hoàn tiền" in reply.text
    assert "BANK-REF-20261214-001" in reply.text


@pytest.mark.asyncio
async def test_forged_or_cross_type_refs_are_blocked_without_calling_gateway() -> None:
    async def fail_if_called(request: Request) -> Response:
        raise AssertionError(f"unexpected gateway call: {request.url}")

    async with AsyncClient(
        transport=MockTransport(fail_if_called), base_url="https://gateway.test"
    ) as http:
        refs = ReferenceRegistry("customer-1")
        device_ref = refs.issue(ResourceType.DEVICE, uuid4())
        deps = HomeCareContext(HomeCareClients(HomeCareClient(http)), refs)
        ctx = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))

        # Forged refs
        for raw in (
            await get_maintenance_schedules(ctx, "forged-device-ref"),
            await get_order_details(ctx, "forged-order-ref"),
            await list_order_returns(ctx, "forged-order-ref"),
            await check_part_compatibility(
                ctx, "forged-product-ref", "AIR_CONDITIONER", "Daikin", "FTKB25"
            ),
            # Wrong resource type (device ref passed to order/product tool)
            await get_order_details(ctx, device_ref),
            await check_part_compatibility(
                ctx, device_ref, "AIR_CONDITIONER", "Daikin", "FTKB25"
            ),
        ):
            assert json.loads(raw)["status"] == ReadStatus.INACCESSIBLE.value

    assert deps.calls == 0
