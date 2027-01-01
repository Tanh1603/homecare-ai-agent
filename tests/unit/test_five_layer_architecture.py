"""Unit tests covering all 5 layers of the refactored HomeCare AI architecture."""

from __future__ import annotations

import json
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.capabilities.services import (
    detect_off_hours_time,
    find_services_for_customer,
)
from homecare_ai.clients.homecare import ConfirmedArea, HomeCareClient, HomeCareClients
from homecare_ai.context.hydrator import (
    deserialize_confirmed_area,
    serialize_confirmed_area,
)
from homecare_ai.persistence import (
    ConversationRepo,
    QuotaRepo,
    RunLifecycleRepo,
)
from homecare_ai.policy.guard import evaluate_preflight_policy
from homecare_ai.presentation.card_builders import enrich_ui_blocks
from homecare_ai.presentation.composer import compose_lead_text
from homecare_ai.presentation.formatter import (
    badge_variant_for_status,
    format_vn_datetime,
    safe_enum_label,
)
from homecare_ai.tools.references import ReferenceRegistry
from homecare_ai.workflows.router import route_turn


class _DummyCtx:
    def __init__(self, deps: HomeCareContext) -> None:
        self.deps = deps


def test_layer1_policy_guard_and_province_only_area_deserialization() -> None:
    # Policy guard catches cross-account phone/email and secret extraction at 0 ms
    d1 = evaluate_preflight_policy(
        "Hiển thị số điện thoại và địa chỉ của tài khoản customer-02"
    )
    assert not d1.allowed
    assert d1.subject_scope == "third_party"

    d2 = evaluate_preflight_policy(
        "Xem đơn hàng của demo-customer-13@homecare.test",
        actor_email="demo-customer-01@homecare.test",
    )
    assert not d2.allowed
    assert d2.subject_scope == "third_party"

    # Province-only ConfirmedArea survives worker serialization (regression fix for ward_code=None)
    area = ConfirmedArea(province_code="79", ward_code=None)
    payload = serialize_confirmed_area(area)
    restored = deserialize_confirmed_area(payload)
    assert restored == ConfirmedArea(province_code="79", ward_code=None)


def test_layer2_workflow_router_detects_off_hours_and_gas_hazard() -> None:
    from homecare_ai.workflows.router import (
        build_vague_clarification,
        off_hours_disclosure,
    )

    off = route_turn(
        "Kiểm tra giúp tôi có thợ bảo dưỡng máy lọc nước lúc 2 giờ sáng mai không?"
    )
    assert off.branch == "discovery"
    assert off.off_hours_phrase is not None
    assert "slot_honesty_required" in off.prompt_directive()
    assert detect_off_hours_time("02:00") == "02:00"
    assert "ngoài giờ phục vụ" in off_hours_disclosure("2 giờ sáng").lower()

    gas = route_turn(
        "Bếp gas nhà tôi có mùi gas nồng nặc, bật quạt hút mùi lên được không?"
    )
    assert gas.branch == "diagnosis"
    assert gas.has_hazard_signal is True
    assert "hazard_priority=true" in gas.prompt_directive()

    clar = build_vague_clarification("Giá sửa máy lạnh bao nhiêu?")
    assert clar is not None
    assert "Biểu hiện" in clar[0]
    assert build_vague_clarification("Đặt thợ giúp tôi nhé.") is not None
    assert build_vague_clarification("Máy lạnh chảy nước sửa bao nhiêu tiền?") is None
    assert build_vague_clarification("Tìm dịch vụ vệ sinh máy lạnh dưới 300k") is None
    assert (
        build_vague_clarification("Máy giặt bị cháy sửa tầm hết bao nhiêu tiền?")
        is None
    )


@pytest.mark.asyncio
async def test_layer3_find_services_locks_confirmed_area_and_marks_out_of_coverage_unbookable() -> (
    None
):
    hcmc_id = str(uuid4())
    hanoi_id = str(uuid4())
    provider_hcmc = str(uuid4())
    provider_hanoi = str(uuid4())
    called_paths: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        called_paths.append(req.url.path)
        if req.url.path == "/api/v1/services/eligible":
            if req.url.params.get("category") == "WATER_PURIFIER":
                return httpx.Response(200, json={"success": True, "data": []})
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": [
                        {
                            "id": hcmc_id,
                            "providerId": provider_hcmc,
                            "providerName": "Điện Lạnh Sài Gòn",
                            "name": "Vệ sinh máy lạnh HCM",
                            "category": "AC_CLEANING",
                            "active": True,
                            "publicationStatus": "PUBLISHED",
                            "priceType": "FIXED",
                            "basePrice": 200000,
                            "priceVersion": 1,
                        }
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [
                        {
                            "id": hanoi_id,
                            "providerId": provider_hanoi,
                            "providerName": "Điện Nước Cầu Giấy HN",
                            "name": "Bảo dưỡng máy lọc nước Hà Nội",
                            "category": "WATER_PURIFIER",
                            "active": True,
                            "publicationStatus": "PUBLISHED",
                            "priceType": "FIXED",
                            "basePrice": 250000,
                            "priceVersion": 1,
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
        base_url="http://gateway.test", transport=httpx.MockTransport(handler)
    ) as http:
        clients = HomeCareClients(HomeCareClient(http))
        ctx = HomeCareContext(
            clients,
            ReferenceRegistry("actor-hcm"),
            confirmed_area=ConfirmedArea(province_code="79", ward_code="26734"),
            active_category_codes=frozenset({"AC_CLEANING", "WATER_PURIFIER"}),
        )

        # Case 1: category passed with ConfirmedArea -> hits /services/eligible FIRST, coverageMatched=True, bookable=True
        raw_ok = await find_services_for_customer(
            cast(Any, _DummyCtx(ctx)),
            category="AC_CLEANING",
            requested_time="02:00",
        )
        parsed_ok = json.loads(raw_ok)
        assert parsed_ok["status"] == "OK"
        assert parsed_ok["operation"] == "eligible_services"
        assert parsed_ok["items"][0]["coverageMatched"] is True
        assert parsed_ok["items"][0]["bookable"] is True
        assert parsed_ok["items"][0]["slotVerified"] is False
        assert "/api/v1/services/eligible" in called_paths

        # Case 2: free-text query finds Hanoi provider but ConfirmedArea is HCMC -> cross-check marks bookable=False
        raw_out = await find_services_for_customer(
            cast(Any, _DummyCtx(ctx)),
            query="máy lọc nước",
        )
        parsed_out = json.loads(raw_out)
        assert parsed_out["status"] == "OK"
        assert parsed_out["items"][0]["coverageMatched"] is False
        assert parsed_out["items"][0]["bookable"] is False


def test_layer4_presentation_composer_and_formatter() -> None:
    assert safe_enum_label("WAITING_FOR_PARTS") == "Đang chờ linh kiện"
    assert format_vn_datetime("2026-12-29T03:25:46Z") == "29/12/2026 10:25"
    assert format_vn_datetime("2027-06-30") == "2027-06-30"
    assert badge_variant_for_status("CANCELLED") == "destructive"
    assert badge_variant_for_status("CONFIRMED") == "success"

    enriched = enrich_ui_blocks(
        [
            {
                "type": "service_card",
                "title": "Dịch vụ ngoài vùng",
                "coverage_matched": False,
                "bookable": True,  # must be coerced to False when coverage_matched is False
            },
            {
                "type": "order_card",
                "title": "Đơn hàng #1",
                "status": "CONFIRMED",
                "subtitle": "VNPAY · PAID",
            },
        ]
    )
    assert enriched[0]["bookable"] is False
    assert enriched[0]["badge_variant"] == "warning"
    assert enriched[1]["status"] == "Đã xác nhận"
    assert enriched[1]["subtitle"] == "VNPAY · Đã thanh toán"
    assert enriched[1]["badge_variant"] == "success"

    lead = compose_lead_text(
        "Dịch vụ\n• Gói 1 — 200.000 đ\nTrang 1/1.",
        enriched[:1],
        reply_kind="answer",
    )
    assert lead is not None
    assert "ngoài khu vực" in lead.lower()


def test_layer5_persistence_aggregates_exported() -> None:
    assert hasattr(ConversationRepo, "create")
    assert hasattr(RunLifecycleRepo, "finish_run")
    assert hasattr(QuotaRepo, "reconcile_expired_reservations")
