"""V2 contract tests: natural renderer, direct streaming, V2 UI blocks, and Phase 08 study telemetry."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic_ai.models.test import TestModel
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.outputs import (
    ProposedMaintenanceAction,
    ReplyPlan,
    build_maintenance_action_block,
    build_saved_address_blocks,
    build_ui_blocks,
    render_reply,
)
from homecare_ai.agents.streaming_reply import stream_direct_verified_reply
from homecare_ai.auth import AuthenticatedActor
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.config import Settings
from homecare_ai.conversation.api import router as ai_router
from homecare_ai.conversation.repository import (
    Base,
    ConversationStore,
    StudyTelemetryRow,
)
from homecare_ai.conversation.schemas import TurnInput
from homecare_ai.conversation.service import (
    ConversationService,
    _validate_and_format_turn,
)
from homecare_ai.tools.evidence import ReadResult
from homecare_ai.tools.references import ReferenceRegistry, ResourceType


class _FakeVerifier:
    def __init__(self, subject: str) -> None:
        self._subject = subject

    async def verify(self, token: str) -> AuthenticatedActor:
        return AuthenticatedActor(
            subject=token or self._subject,
            roles=frozenset({"CUSTOMER"}),
            permissions=frozenset(),
            access_token=token,
        )


def test_natural_grounded_renderer_formats_services_and_intent() -> None:
    evidence = {
        "ev-1": ReadResult(
            status=ReadStatus.OK,
            operation="services",
            items=(
                {
                    "name": "Vệ sinh máy lạnh treo tường",
                    "providerName": "Điện lạnh HomeCare",
                    "priceType": "FIXED",
                    "fixedPriceVnd": 150000,
                    "inspectionFee": 50000,
                    "inspectionFeePolicy": "Miễn phí nếu đồng ý sửa chữa",
                    "inspectionFeeWarning": "Khách hủy sau khi khảo sát cần trả phí kiểm tra",
                    "durationMinutes": 60,
                    "providerRatingAvg": 4.8,
                    "providerReviewCount": 120,
                },
            ),
        )
    }
    reply = render_reply(
        ReplyPlan(
            kind="answer",
            evidence_refs=["ev-1"],
            presentation_intent="recommendation",
        ),
        evidence,
    )
    assert reply.presentation_intent == "recommendation"
    assert "Mình tìm thấy các lựa chọn phù hợp" in reply.text
    assert "Vệ sinh máy lạnh treo tường" in reply.text
    assert "150.000 đ" in reply.text
    assert "Miễn phí nếu đồng ý sửa chữa" in reply.text
    assert "Khách hủy sau khi khảo sát cần trả phí kiểm tra" in reply.text
    assert "4,8/5 (120 đánh giá)" in reply.text
    assert "mở thẻ bên dưới" in reply.text


def test_direct_streaming_reconstructs_exact_text_without_llm() -> None:
    source = (
        "Mình tìm thấy dịch vụ Vệ sinh máy lạnh treo tường — Đơn vị: Điện lạnh HomeCare.\n"
        "Giá cố định: 150.000 đ · Thời lượng: 60 phút · Đánh giá: 4,8/5 (120 đánh giá).\n"
        "Bạn có thể mở thẻ bên dưới để tiếp tục đặt lịch."
    )

    async def _collect(text: str) -> list[str]:
        return [
            chunk async for chunk in stream_direct_verified_reply(text, chunk_size=40)
        ]

    chunks = asyncio.run(_collect(source))
    assert len(chunks) >= 3
    assert "".join(chunks) == source

    with pytest.raises(ValueError, match="invalid source text"):
        asyncio.run(_collect(""))


def test_v2_ui_blocks_build_order_quotation_and_saved_address_cards() -> None:
    actor = "user-v2"
    registry = ReferenceRegistry(actor)
    order_id = uuid4()
    quote_id = uuid4()
    order_ref = registry.issue(ResourceType.ORDER, order_id)
    quote_ref = registry.issue(ResourceType.QUOTATION, quote_id)

    evidence = {
        "ev-order": ReadResult(
            status=ReadStatus.OK,
            operation="orders",
            items=(
                {
                    "ref": order_ref,
                    "merchantName": "Linh kiện Điện Lạnh Minh Khang",
                    "paymentMethod": "COD",
                    "paymentStatus": "UNPAID",
                    "status": "CONFIRMED",
                    "totalAmount": 900000,
                },
            ),
        ),
        "ev-quote": ReadResult(
            status=ReadStatus.OK,
            operation="quotations",
            items=(
                {
                    "ref": quote_ref,
                    "version": 2,
                    "quoteKind": "REPAIR",
                    "status": "SENT",
                    "totalDueAfterCredit": 450000,
                    "validUntil": "2026-12-25",
                },
            ),
        ),
    }

    blocks = build_ui_blocks(["ev-order", "ev-quote"], evidence, registry, actor)
    assert len(blocks) == 2
    assert blocks[0]["type"] == "order_card"
    assert blocks[0]["resource_id"] == str(order_id)
    assert blocks[0]["subtitle"] == "COD · UNPAID"
    assert blocks[0]["price_vnd"] == 900000

    assert blocks[1]["type"] == "quotation_card"
    assert blocks[1]["resource_id"] == str(quote_id)
    assert blocks[1]["title"] == "Báo giá dịch vụ (v2)"
    assert blocks[1]["price_vnd"] == 450000

    # Zero totalDueAfterCredit must stay 0 (never fall back to itemsTotal)
    zero_quote_ref = registry.issue(ResourceType.QUOTATION, uuid4())
    zero_booking_ref = registry.issue(ResourceType.BOOKING, uuid4())
    zero_evidence = {
        "ev-zero-quote": ReadResult(
            status=ReadStatus.OK,
            operation="quotations",
            items=(
                {
                    "ref": zero_quote_ref,
                    "version": 1,
                    "itemsTotal": 150000,
                    "totalDueAfterCredit": 0,
                    "status": "SENT",
                },
            ),
        ),
        "ev-zero-booking": ReadResult(
            status=ReadStatus.OK,
            operation="bookings",
            items=(
                {
                    "ref": zero_booking_ref,
                    "serviceName": "Bảo hành miễn phí",
                    "quotedPrice": 0,
                    "agreedFixedPrice": 200000,
                    "status": "CONFIRMED",
                },
            ),
        ),
    }
    zero_blocks = build_ui_blocks(
        ["ev-zero-quote", "ev-zero-booking"], zero_evidence, registry, actor
    )
    assert zero_blocks[0]["price_vnd"] == 0
    assert zero_blocks[1]["price_vnd"] == 0

    # Cross-actor / unresolved reference fails closed for order_card and quotation_card
    cross_actor_blocks = build_ui_blocks(
        ["ev-order", "ev-quote"], evidence, registry, "other-actor"
    )
    assert cross_actor_blocks == []

    # saved_address selection must never leak user address label into LLM prompt
    turn = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Nhà anh Tuấn 123 Lê Lợi 0909123456",
        turn_type="selection",
        selection_kind="saved_address",
        address_id=uuid4(),
    )
    reads = HomeCareContext(
        HomeCareClients(HomeCareClient(httpx.AsyncClient(base_url="http://test"))),
        registry,
    )
    model_prompt = _validate_and_format_turn(turn, turn.message, reads, actor)
    assert model_prompt == "[selection:saved_address]"
    assert "Tuấn" not in model_prompt
    assert "0909123456" not in model_prompt

    addr_id = str(uuid4())
    addr_blocks = build_saved_address_blocks(
        [
            {
                "id": addr_id,
                "label": "Nhà riêng",
                "wardName": "Phường Bến Nghé",
                "provinceName": "TP. Hồ Chí Minh",
                "streetAddress": "123 Lê Lợi (private)",
                "phone": "0909999999",
                "defaultShipping": True,
            }
        ]
    )
    assert len(addr_blocks) == 1
    assert addr_blocks[0] == {
        "type": "saved_address_choice",
        "resource_id": addr_id,
        "title": "Nhà riêng",
        "subtitle": "Phường Bến Nghé, TP. Hồ Chí Minh",
        "status": "DEFAULT",
    }
    assert "0909999999" not in str(addr_blocks)
    assert "123 Lê Lợi" not in str(addr_blocks)


def test_study_telemetry_endpoint_records_valid_and_blocks_pii() -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    store = ConversationStore(sessions)

    settings_kwargs: dict[str, Any] = {
        "_env_file": None,
        "ai_gateway_secret": "test-secret",
    }
    settings = Settings(**settings_kwargs)
    app = FastAPI()
    app.include_router(ai_router)
    app.state.settings = settings
    app.state.jwt_verifier = _FakeVerifier("user-study")
    app.state.conversation_service = ConversationService(settings, TestModel(), store)

    headers = {
        "X-Internal-Gateway-Secret": "test-secret",
        "Authorization": "Bearer user-study",
    }

    async def _exercise() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            ok = await client.post(
                "/api/v1/ai/telemetry/events",
                headers=headers,
                json={
                    "events": [
                        {
                            "event_type": "task_started",
                            "study_condition": "AI_ASSISTED",
                            "study_session_id": "sess-001",
                            "task_code": "T1_BOOK_AC_CLEAN",
                            "screen_name": "AiAssistantScreen",
                            "client_timestamp_ms": 1797400000000,
                        },
                        {
                            "event_type": "ai_response_completed",
                            "study_condition": "AI_ASSISTED",
                            "study_session_id": "sess-001",
                            "task_code": "T1_BOOK_AC_CLEAN",
                            "duration_ms": 12500,
                            "success": True,
                            "metadata": {
                                "response_kind": "answer",
                                "ui_block_count": "2",
                            },
                        },
                    ]
                },
            )
            assert ok.status_code == 202
            assert ok.json()["data"]["accepted"] == 2

            # Reject PII-like and non-allowlisted metadata keys (including reply_kind)
            for bad_meta in (
                {"customer_phone": "0909123456"},
                {"reply_kind": "answer"},
                {"agent_condition": "B"},
                {"arbitrary_note": "free text"},
            ):
                bad = await client.post(
                    "/api/v1/ai/telemetry/events",
                    headers=headers,
                    json={
                        "events": [
                            {
                                "event_type": "user_action",
                                "study_condition": "MANUAL",
                                "study_session_id": "sess-001",
                                "task_code": "T1_BOOK_AC_CLEAN",
                                "metadata": bad_meta,
                            }
                        ]
                    },
                )
                assert bad.status_code == 422

    asyncio.run(_exercise())

    with sessions() as session:
        rows = session.scalars(select(StudyTelemetryRow)).all()
        assert len(rows) == 2
        assert {r.event_type for r in rows} == {"task_started", "ai_response_completed"}
        assert all(r.owner_id == "user-study" for r in rows)


def test_hybrid_maintenance_action_block_validation_and_noop() -> None:
    actor = "user-hybrid"
    registry = ReferenceRegistry(actor)
    device_id = uuid4()
    schedule_id = uuid4()
    dev_ref = registry.issue(ResourceType.DEVICE, device_id)
    sched_ref = registry.issue(ResourceType.MAINTENANCE_SCHEDULE, schedule_id)

    evidence = {
        "ev-sched": ReadResult(
            status=ReadStatus.OK,
            operation="maintenance_schedules",
            items=(
                {
                    "ref": sched_ref,
                    "deviceRef": dev_ref,
                    "title": "Vệ sinh lưới lọc",
                    "cadenceMonths": 3,
                    "dueOn": "2027-01-20",
                    "reminderEnabled": False,
                },
            ),
        )
    }

    # 1. Enable reminder -> emits confirmation card
    enable = ProposedMaintenanceAction(
        action="set_maintenance_reminder",
        schedule_ref=sched_ref,
        device_label="Máy lạnh phòng khách",
        desired_enabled=True,
    )
    block = build_maintenance_action_block(
        enable, ["ev-sched"], evidence, registry, actor
    )
    assert block is not None
    assert block["type"] == "maintenance_action"
    assert block["resource_id"] == str(schedule_id)
    assert block["device_id"] == str(device_id)
    assert block["current_enabled"] is False
    assert block["desired_enabled"] is True
    assert block["requires_confirmation"] is True

    # 2. Already disabled -> no mutation card + Vietnamese no-op notice
    disable = ProposedMaintenanceAction(
        action="set_maintenance_reminder",
        schedule_ref=sched_ref,
        desired_enabled=False,
    )
    assert (
        build_maintenance_action_block(disable, ["ev-sched"], evidence, registry, actor)
        is None
    )
    reply = render_reply(
        ReplyPlan(kind="answer", evidence_refs=["ev-sched"], proposed_action=disable),
        evidence,
    )
    assert "đang được tắt" in reply.text

    # 3. Cross-actor / forged ref fails closed
    assert (
        build_maintenance_action_block(
            enable, ["ev-sched"], evidence, registry, "other-actor"
        )
        is None
    )

    # 4. Create schedule -> emits editable confirmation card
    create = ProposedMaintenanceAction(
        action="create_maintenance_schedule",
        device_ref=dev_ref,
        device_label="Máy lạnh phòng khách",
        title="Vệ sinh máy lạnh",
        cadence_months=3,
        due_on="2027-01-20",
        reminder_lead_time_days=5,
    )
    c_block = build_maintenance_action_block(
        create, ["ev-sched"], evidence, registry, actor
    )
    assert c_block is not None
    assert c_block["action"] == "create_maintenance_schedule"
    assert c_block["device_id"] == str(device_id)
    assert c_block["cadence_months"] == 3
    assert c_block["due_on"] == "2027-01-20"
    # Model-supplied spoofed device_label is ignored when not in verified evidence
    assert c_block["device_label"] is None

    # 5. Verified device_label comes strictly from evidence, never model output
    other_dev_ref = registry.issue(ResourceType.DEVICE, uuid4())
    ev_with_dev = {
        **evidence,
        "ev-dev": ReadResult(
            status=ReadStatus.OK,
            operation="devices",
            items=({"ref": dev_ref, "name": "Daikin Phòng Khách (Thật)"},),
        ),
    }
    spoofed = ProposedMaintenanceAction(
        action="set_maintenance_reminder",
        schedule_ref=sched_ref,
        device_label="Tủ lạnh giả mạo",
        desired_enabled=True,
    )
    verified_block = build_maintenance_action_block(
        spoofed, ["ev-sched", "ev-dev"], ev_with_dev, registry, actor
    )
    assert verified_block is not None
    assert verified_block["device_label"] == "Daikin Phòng Khách (Thật)"

    # 6. Mismatched schedule_ref (device A) + device_ref (device B) is rejected
    mismatched = ProposedMaintenanceAction(
        action="set_maintenance_reminder",
        schedule_ref=sched_ref,
        device_ref=other_dev_ref,
        desired_enabled=True,
    )
    assert (
        build_maintenance_action_block(
            mismatched, ["ev-sched"], evidence, registry, actor
        )
        is None
    )

    # 7. Missing cadence_months has NO silent default -> returns None
    missing_cadence = ProposedMaintenanceAction(
        action="create_maintenance_schedule",
        device_ref=dev_ref,
        title="Vệ sinh",
        due_on="2027-01-20",
    )
    assert (
        build_maintenance_action_block(
            missing_cadence, ["ev-sched"], evidence, registry, actor
        )
        is None
    )

    # 8. Never emit actionable cards for safety_escalation or incomplete clarification
    assert (
        build_maintenance_action_block(
            enable,
            ["ev-sched"],
            evidence,
            registry,
            actor,
            reply_kind="safety_escalation",
        )
        is None
    )
    assert (
        build_maintenance_action_block(
            enable,
            ["ev-sched"],
            evidence,
            registry,
            actor,
            reply_kind="answer",
            requested_fields=["device"],
        )
        is None
    )


def test_deterministic_maintenance_planner_and_image_validation() -> None:
    import base64
    from datetime import date

    from homecare_ai.agents.maintenance_planner import (
        add_months,
        build_multi_device_plan,
    )
    from homecare_ai.agents.outputs import DiagnosticAssessment, build_diagnostic_block
    from homecare_ai.conversation.service import _decode_image_attachment

    # Leap-year and month-end clamping
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2025, 1, 31), 1) == date(2025, 2, 28)

    devices = [
        {"ref": "d1", "name": "Máy lạnh Daikin", "status": "ACTIVE"},
        {"ref": "d2", "name": "Máy giặt LG", "status": "ACTIVE"},
        {"ref": "d3", "name": "Tủ lạnh cũ", "status": "ARCHIVED"},
    ]
    schedules = {
        "d1": [
            {
                "ref": "s1",
                "title": "Vệ sinh lưới lọc",
                "dueOn": "2026-12-10",
                "cadenceMonths": 3,
                "status": "SCHEDULED",
            }
        ],
    }
    plan = build_multi_device_plan(
        devices, schedules, today=date(2026, 12, 17), horizon_months=6
    )
    assert len(plan) == 2  # Archived d3 excluded
    assert plan[0]["device_ref"] == "d1"
    assert plan[0]["priority"] == "HIGH"
    assert plan[1]["device_ref"] == "d2"
    assert plan[1]["missing_information"] is True
    assert plan[1]["cadence_months"] is None

    # Valid PNG accepted; spoofed MIME rejected
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    ok_turn = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Kiểm tra ảnh máy lạnh",
        image_base64=base64.b64encode(png_bytes).decode("ascii"),
        image_mime_type="image/png",
    )
    decoded = _decode_image_attachment(ok_turn)
    assert decoded == (png_bytes, "image/png")

    bad_turn = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Ảnh giả",
        image_base64=base64.b64encode(b"not-a-jpeg").decode("ascii"),
        image_mime_type="image/jpeg",
    )
    with pytest.raises(ValueError, match="MIME"):
        _decode_image_attachment(bad_turn)

    # Diagnostic block separates observations and possible causes
    diag = build_diagnostic_block(
        DiagnosticAssessment(
            observations=["Dàn lạnh đóng tuyết"],
            possible_causes=["Thiếu gas hoặc nghẹt lưới lọc"],
            uncertainty="medium",
            safety_status="needs_professional_inspection",
            recommended_next_step="Đặt lịch kỹ thuật viên kiểm tra",
        )
    )
    assert diag is not None
    assert diag["type"] == "diagnostic_card"
