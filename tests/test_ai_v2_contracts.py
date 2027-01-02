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

    # Valid 1x1 PNG accepted (re-encoded cleanly via Pillow); corrupt header-only PNG & spoofed MIME rejected
    valid_png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    ok_turn = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Kiểm tra ảnh máy lạnh",
        image_base64=valid_png_b64,
        image_mime_type="image/png",
    )
    decoded = _decode_image_attachment(ok_turn)
    assert decoded is not None
    assert decoded[1] == "image/png"
    assert decoded[0].startswith(b"\x89PNG\r\n\x1a\n")

    corrupt_png = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Ảnh hỏng",
        image_base64=base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16).decode(
            "ascii"
        ),
        image_mime_type="image/png",
    )
    with pytest.raises(ValueError, match="corrupt|incomplete"):
        _decode_image_attachment(corrupt_png)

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


def test_image_fingerprint_conflict_and_history_stripping() -> None:
    import asyncio
    import base64
    from uuid import UUID

    from homecare_ai.agents.runtime import _strip_binary_parts
    from homecare_ai.conversation.repository import turn_fingerprint
    from homecare_ai.conversation.service import _decode_image_attachment, _fingerprint

    png_a = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    # Second valid 1x1 white PNG (different pixels/SHA-256)
    png_b = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
    mid = uuid4()
    t_a = TurnInput(
        message_id=mid,
        expected_version=0,
        message="Kiểm tra ảnh",
        image_base64=png_a,
        image_mime_type="image/png",
    )
    t_b = TurnInput(
        message_id=mid,
        expected_version=0,
        message="Kiểm tra ảnh",
        image_base64=png_b,
        image_mime_type="image/png",
    )
    fp_a = _fingerprint(t_a, "Kiểm tra ảnh", _decode_image_attachment(t_a))
    fp_b = _fingerprint(t_b, "Kiểm tra ảnh", _decode_image_attachment(t_b))
    fp_text = turn_fingerprint("Kiểm tra ảnh")
    assert fp_a != fp_b
    assert fp_a != fp_text

    # Same message_id + different image triggers CONFLICT in ConversationStore
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conv = store.create("owner-img")
    from homecare_ai.conversation.repository import ClaimStatus

    st1, _ = store.claim(
        "owner-img", UUID(conv.id), mid, 0, "Kiểm tra ảnh", fingerprint=fp_a
    )
    assert st1 is ClaimStatus.CLAIMED
    st2, _ = store.claim(
        "owner-img", UUID(conv.id), mid, 0, "Kiểm tra ảnh", fingerprint=fp_b
    )
    assert st2 is ClaimStatus.CONFLICT
    st3, _ = store.claim(
        "owner-img", UUID(conv.id), mid, 0, "Kiểm tra ảnh", fingerprint=fp_a
    )
    assert st3 is ClaimStatus.REPLAY

    # Binary parts stripped while keeping text context
    raw_hist = [
        {
            "kind": "request",
            "parts": [
                {
                    "part_kind": "user-prompt",
                    "content": [
                        "Máy lạnh rò nước",
                        {
                            "kind": "binary",
                            "data": base64.b64encode(b"x").decode(),
                            "media_type": "image/png",
                        },
                    ],
                }
            ],
        }
    ]
    cleaned = _strip_binary_parts(raw_hist)
    assert "binary" not in str(cleaned)
    assert "Máy lạnh rò nước" in str(cleaned)
    assert "không lưu dữ liệu nhị phân" in str(cleaned)
    _ = asyncio


def test_diagnostic_agent_receives_image_directly_and_context_clears() -> None:
    import asyncio
    import base64
    from unittest.mock import patch

    from pydantic_ai import BinaryContent
    from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
    from pydantic_ai.models.function import AgentInfo, FunctionModel

    from homecare_ai.agents.runtime import run_turn

    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    seen_specialist_prompts: list[object] = []

    def orchestrator_fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if info.output_tools and "primary_intent" in (
            info.output_tools[0].parameters_json_schema.get("properties") or {}
        ):
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args={"primary_intent": "diagnosis"},
                    )
                ]
            )
        if info.function_tools and any(
            t.name == "delegate_diagnostic" for t in info.function_tools
        ):
            if len(messages) == 1:
                return ModelResponse(
                    parts=[
                        ToolCallPart(
                            tool_name="delegate_diagnostic",
                            args={"question": "Phân tích ảnh máy lạnh"},
                        )
                    ]
                )
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args={
                            "kind": "clarification",
                            "requested_fields": ["symptoms"],
                        },
                    )
                ]
            )
        # Specialist call
        seen_specialist_prompts.append(messages[0].parts[0].content)  # type: ignore[union-attr]
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="final_result",
                    args={
                        "status": "ok",
                        "summary_vi": "Đã nhận ảnh và phân tích sơ bộ.",
                    },
                )
            ]
        )

    settings_kwargs: dict[str, Any] = {"_env_file": None}
    s = Settings(**settings_kwargs)
    reads = HomeCareContext(
        HomeCareClients(HomeCareClient(httpx.AsyncClient(base_url="http://test"))),
        ReferenceRegistry("owner-diag"),
    )
    _ = patch
    res = asyncio.run(
        run_turn(
            s,
            FunctionModel(orchestrator_fn),
            reads,
            "Kiểm tra ảnh",
            [],
            image_content=(png_bytes, "image/png"),
        )
    )
    assert not res.failed
    assert reads.image_content is None  # cleared in finally
    assert len(seen_specialist_prompts) == 1
    content = seen_specialist_prompts[0]
    assert isinstance(content, list)
    assert any(
        isinstance(part, BinaryContent) and part.media_type == "image/png"
        for part in content
    )
    assert res.message_history is not None
    assert "iVBORw0KGgo" not in str(res.message_history)


def test_plan_multi_device_maintenance_tool_and_ui_blocks() -> None:
    import asyncio
    from unittest.mock import AsyncMock

    from homecare_ai.clients.homecare.client import GatewayResult
    from homecare_ai.clients.homecare.schemas import PageData, PageMetadata
    from homecare_ai.tools.household import plan_multi_device_maintenance

    actor = "owner-plan"
    dev1 = uuid4()
    dev2 = uuid4()
    sched1 = uuid4()
    registry = ReferenceRegistry(actor)
    clients = HomeCareClients(HomeCareClient(httpx.AsyncClient(base_url="http://test")))
    page_meta = PageMetadata(page=1, size=20, totalItems=2, totalPages=1)
    clients.household.list_devices = AsyncMock(
        return_value=GatewayResult(
            ReadStatus.OK,
            data=PageData(
                items=[
                    {"id": str(dev1), "name": "Máy lạnh Daikin", "status": "ACTIVE"},
                    {"id": str(dev2), "name": "Máy giặt LG", "status": "ACTIVE"},
                ],
                pagination=page_meta,
            ),
        )
    )
    clients.household.list_maintenance_schedules = AsyncMock(
        side_effect=[
            GatewayResult(
                ReadStatus.OK,
                data=PageData(
                    items=[
                        {
                            "id": str(sched1),
                            "title": "Vệ sinh lưới lọc",
                            "dueOn": "2026-12-10",
                            "cadenceMonths": 3,
                            "status": "SCHEDULED",
                        }
                    ],
                    pagination=page_meta,
                ),
            ),
            GatewayResult(ReadStatus.OK, data=PageData(items=[], pagination=page_meta)),
        ]
    )
    clients.household.list_care_history = AsyncMock(
        return_value=GatewayResult(
            ReadStatus.OK,
            data=PageData(
                items=[{"title": "Sửa bơm xả", "occurredAt": "2026-08-01T10:00:00Z"}],
                pagination=page_meta,
            ),
        )
    )
    reads = HomeCareContext(clients, registry)

    class _FakeCtx:
        deps = reads

    raw_json = asyncio.run(plan_multi_device_maintenance(_FakeCtx(), horizon_months=6))  # type: ignore[arg-type]
    import json

    recorded = json.loads(raw_json)
    assert recorded["operation"] == "maintenance_plan"
    assert len(recorded["items"]) == 2
    assert "2026-08-01" in recorded["items"][1]["reason"]

    blocks = build_ui_blocks(
        [recorded["evidence_ref"]], reads.evidence, registry, actor
    )
    assert len(blocks) == 2
    assert blocks[0]["type"] == "maintenance_plan"
    assert blocks[0]["device_id"] == str(dev1)
    assert blocks[0]["resource_id"] == str(sched1)
    assert blocks[1]["device_id"] == str(dev2)
    assert blocks[1]["resource_id"] is None
    assert blocks[1]["missing_information"] == ["Cần chọn ngày đến hạn và chu kỳ"]


def test_diagnostic_render_reply_and_evaluate_study_outcomes() -> None:
    from homecare_ai.agents.outputs import (
        DiagnosticAssessment,
        ReplyPlan,
        render_reply,
    )
    from homecare_ai.tools.evidence import ReadResult

    assessment = DiagnosticAssessment(
        observations=["Lưới lọc máy lạnh bám nhiều bụi"],
        possible_causes=["Lâu ngày chưa vệ sinh"],
        uncertainty="low",
        safety_status="caution",
        recommended_next_step="Ngắt nguồn và vệ sinh lưới lọc định kỳ",
    )
    # 1. Diagnostic answer allowed without Java evidence_refs
    reply = render_reply(
        ReplyPlan(kind="answer", evidence_refs=[], diagnostic_assessment=assessment),
        {},
    )
    assert reply.kind == "answer"
    assert "Lưới lọc máy lạnh bám nhiều bụi" in reply.text
    assert "không thay thế kiểm tra trực tiếp" in reply.text

    # 2. Non-diagnostic answer still strictly requires evidence_refs
    with pytest.raises(ValueError, match="requires evidence"):
        render_reply(ReplyPlan(kind="answer", evidence_refs=[]), {})

    # 3. Diagnostic answer ignores invalid/unrelated evidence_ref instead of showing invalid-param text
    ev = {"bad-ref": ReadResult(ReadStatus.INVALID, "devices")}
    reply_inv = render_reply(
        ReplyPlan(
            kind="answer", evidence_refs=["bad-ref"], diagnostic_assessment=assessment
        ),
        ev,
    )
    assert "Tham số hoặc lựa chọn không hợp lệ" not in reply_inv.text
    assert "Lưới lọc máy lạnh bám nhiều bụi" in reply_inv.text

    # 4. evaluate_study cross-checks Java domain outcomes
    import sys
    from pathlib import Path

    scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import importlib

    es = importlib.import_module("evaluate_study")

    events = [
        {
            "study_session_id": "S1",
            "task_code": "T1",
            "study_condition": "AI_ASSISTED",
            "event_type": "task_started",
            "client_timestamp_ms": 1000,
        },
        {
            "study_session_id": "S1",
            "task_code": "T1",
            "study_condition": "AI_ASSISTED",
            "event_type": "task_finished",
            "client_timestamp_ms": 5000,
            "success": True,
        },
        {
            "study_session_id": "S1",
            "task_code": "T2",
            "study_condition": "AI_ASSISTED",
            "event_type": "task_started",
            "client_timestamp_ms": 6000,
        },
        {
            "study_session_id": "S1",
            "task_code": "T2",
            "study_condition": "AI_ASSISTED",
            "event_type": "task_finished",
            "client_timestamp_ms": 9000,
            "success": True,
        },
    ]
    summary = es.summarize_telemetry(
        events,
        verified_outcomes={"S1:T1": {"verified": True}, "S1:T2": {"verified": False}},
    )
    ai = summary["conditions"]["AI_ASSISTED"]
    assert ai["tcr"] == 1.0
    assert ai["reported_completed"] == 2
    assert ai["tcr_verified"] == 0.5
    assert ai["verified_completed"] == 1
    assert ai["verified_failed"] == 1
    assert ai["unverified"] == 0
    assert ai["verification_coverage"] == 1.0

    # Strict boolean check & study_condition disambiguation
    with pytest.raises(ValueError, match="strict boolean"):
        es.summarize_telemetry(
            events, verified_outcomes={"S1:AI_ASSISTED:T1": {"verified": "false"}}
        )


def test_run_handoff_store_encryption_and_single_use() -> None:
    import asyncio

    from homecare_ai.stream import RunHandoff, RunHandoffStore

    class _FakeRedis:
        def __init__(self) -> None:
            self.data: dict[str, bytes] = {}
            self.ttls: dict[str, int] = {}

        async def set(self, key: str, value: bytes, ex: int = 0) -> None:
            self.data[key] = value
            self.ttls[key] = ex

        async def getdel(self, key: str) -> bytes | None:
            return self.data.pop(key, None)

        async def delete(self, key: str) -> None:
            self.data.pop(key, None)

    fake: Any = _FakeRedis()
    store = RunHandoffStore(fake, "super-secret-gateway-key", ttl_seconds=90)
    hid = uuid4()
    secret_jwt = "eyJhbGciOiJFUzI1NiJ9.payload.sig"
    asyncio.run(
        store.put(
            hid,
            RunHandoff(access_token=secret_jwt, image_content=(b"PNG", "image/png")),
        )
    )
    stored = fake.data[RunHandoffStore.key(hid)]
    assert secret_jwt.encode() not in stored  # encrypted at rest in Redis
    assert b"PNG" not in stored
    assert fake.ttls[RunHandoffStore.key(hid)] == 90

    first = asyncio.run(store.pop(hid))
    assert first == RunHandoff(
        access_token=secret_jwt, image_content=(b"PNG", "image/png")
    )
    # Single-use: second pop returns None
    assert asyncio.run(store.pop(hid)) is None


def test_phase_06_3_hazard_override_grounding_planner_errors_and_worker_sync() -> None:
    import asyncio
    import json
    from unittest.mock import AsyncMock
    from uuid import UUID

    from homecare_ai.agents.outputs import (
        DiagnosticAssessment,
        ProposedMaintenanceAction,
        ReplyPlan,
        render_reply,
    )
    from homecare_ai.agents.runtime import TurnResult
    from homecare_ai.clients.homecare.client import GatewayResult
    from homecare_ai.clients.homecare.schemas import PageData, PageMetadata
    from homecare_ai.conversation.service import _build_turn_ui_blocks
    from homecare_ai.tools.evidence import ReadResult
    from homecare_ai.tools.household import plan_multi_device_maintenance
    from homecare_ai.worker import process_run

    hazard = DiagnosticAssessment(
        observations=["Ổ cắm cháy sém, lộ dây đồng"],
        possible_causes=["Chập mạch"],
        uncertainty="low",
        safety_status="hazard",
        recommended_next_step="Ngắt cầu dao nếu an toàn và gọi thợ điện",
    )
    # 1. Hazard overrides answer, clarification, and evidence-backed answer
    ev_ref = "ev-1"
    ev = {ev_ref: ReadResult(ReadStatus.OK, "devices", ({"ref": "d", "name": "AC"},))}
    for plan in (
        ReplyPlan(kind="answer", evidence_refs=[], diagnostic_assessment=hazard),
        ReplyPlan(
            kind="clarification",
            requested_fields=["symptoms"],
            diagnostic_assessment=hazard,
        ),
        ReplyPlan(kind="answer", evidence_refs=[ev_ref], diagnostic_assessment=hazard),
    ):
        r = render_reply(plan, ev)
        assert r.kind == "safety_escalation"
        assert "khói" in r.text

    # 2. _build_turn_ui_blocks suppresses maintenance_action during safety_escalation
    actor = "owner-haz"
    dev_id = uuid4()
    reg = ReferenceRegistry(actor)
    dref = reg.issue(ResourceType.DEVICE, dev_id)
    reads = HomeCareContext(
        HomeCareClients(HomeCareClient(httpx.AsyncClient(base_url="http://test"))),
        reg,
    )
    reads.evidence["ev-dev"] = ReadResult(
        ReadStatus.OK, "devices", ({"ref": dref, "name": "AC"},)
    )
    haz_plan = ReplyPlan(
        kind="answer",
        evidence_refs=["ev-dev"],
        diagnostic_assessment=hazard,
        proposed_action=ProposedMaintenanceAction(
            action="create_maintenance_schedule",
            device_ref=dref,
            title="Vệ sinh",
            cadence_months=6,
            due_on="2027-01-01",
        ),
    )
    haz_reply = render_reply(haz_plan, reads.evidence)
    blocks = asyncio.run(
        _build_turn_ui_blocks(
            TurnResult(haz_reply, {}, False, None, haz_plan), reads, actor
        )
    )
    assert [b["type"] for b in blocks] == ["diagnostic_card"]

    # 3. Diagnostic assessment rejects fabricated price/warranty claims without evidence
    for bad_text in (
        "Chi phí sửa khoảng 250.000 đ",
        "Trường hợp này chắc chắn được bảo hành",
    ):
        bad_diag = DiagnosticAssessment(
            observations=[bad_text],
            possible_causes=["Lỗi"],
            uncertainty="low",
            safety_status="caution",
        )
        with pytest.raises(ValueError, match="unverified"):
            render_reply(
                ReplyPlan(
                    kind="answer", evidence_refs=[], diagnostic_assessment=bad_diag
                ),
                {},
            )

    # 4. Planner distinguishes UNAVAILABLE schedule API from EMPTY & tracks truncation
    clients = HomeCareClients(HomeCareClient(httpx.AsyncClient(base_url="http://test")))
    dev_a, dev_b = uuid4(), uuid4()
    pm = PageMetadata(page=1, size=20, totalItems=2, totalPages=1)
    clients.household.list_devices = AsyncMock(
        return_value=GatewayResult(
            ReadStatus.OK,
            data=PageData(
                items=[
                    {"id": str(dev_a), "name": "AC Err", "status": "ACTIVE"},
                    {"id": str(dev_b), "name": "AC Empty", "status": "ACTIVE"},
                ],
                pagination=pm,
            ),
        )
    )
    clients.household.list_maintenance_schedules = AsyncMock(
        side_effect=[
            GatewayResult(ReadStatus.UNAVAILABLE),
            GatewayResult(ReadStatus.OK, data=PageData(items=[], pagination=pm)),
        ]
    )
    clients.household.list_care_history = AsyncMock(
        return_value=GatewayResult(
            ReadStatus.OK, data=PageData(items=[], pagination=pm)
        )
    )
    p_reads = HomeCareContext(clients, ReferenceRegistry(actor))

    class _Ctx:
        deps = p_reads

    raw_plan = json.loads(asyncio.run(plan_multi_device_maintenance(_Ctx(), 6)))  # type: ignore[arg-type]
    by_name = {i["device_name"]: i for i in raw_plan["items"]}
    assert by_name["AC Err"]["unverified"] is True
    assert by_name["AC Err"]["priority"] == "UNVERIFIED"
    assert by_name["AC Empty"]["missing_information"] is True
    assert clients.household.list_care_history.await_count == 1  # skipped AC Err
    p_blocks = build_ui_blocks(
        [raw_plan["evidence_ref"]], p_reads.evidence, p_reads.refs, actor
    )
    err_block = next(b for b in p_blocks if b["device_label"] == "AC Err")
    assert err_block["device_id"] is None  # non-actionable on Mobile

    # 5. Worker missing handoff (crash after GETDEL) & cancelled terminal SSE sync
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conv = store.create("owner-w")
    emitted: list[tuple[str, dict[str, Any]]] = []

    class _FakeEvents:
        async def append(self, run_id: UUID, event: str, data: dict[str, Any]) -> str:
            emitted.append((event, data))
            return "1-0"

    class _EmptyHandoff:
        async def pop(self, hid: UUID) -> None:
            return None

    t_in = TurnInput(message_id=uuid4(), expected_version=0, message="Hi")
    _, row = store.enqueue_run(
        "owner-w",
        UUID(conv.id),
        t_in,
        {"pending": True, "handoff_id": str(uuid4())},
    )
    assert row is not None
    settings_kwargs: dict[str, Any] = {"_env_file": None}
    asyncio.run(
        process_run(
            store,
            _FakeEvents(),  # type: ignore[arg-type]
            UUID(row.id),
            "w1",
            lambda s: (_ for _ in ()),  # type: ignore[arg-type,return-value]
            settings=Settings(**settings_kwargs),
            model=TestModel(),
            gateway_http=httpx.AsyncClient(base_url="http://test"),
            handoff_store=_EmptyHandoff(),  # type: ignore[arg-type]
        )
    )
    assert emitted[-1] == ("error", {"status": "FAILED"})

    # Now simulate cancel_requested while worker is RUNNING before handoff pop raises
    emitted.clear()
    conv2 = store.create("owner-w2")
    t_in2 = TurnInput(message_id=uuid4(), expected_version=0, message="Hi")
    _, row2 = store.enqueue_run(
        "owner-w2",
        UUID(conv2.id),
        t_in2,
        {"pending": True, "handoff_id": str(uuid4())},
    )
    assert row2 is not None
    run2_id = UUID(row2.id)

    class _CancelThenFailHandoff:
        async def pop(self, hid: UUID) -> None:
            store.cancel_run("owner-w2", UUID(conv2.id), run2_id)
            raise RuntimeError("boom during inference")

    asyncio.run(
        process_run(
            store,
            _FakeEvents(),  # type: ignore[arg-type]
            run2_id,
            "w2",
            lambda s: (_ for _ in ()),  # type: ignore[arg-type,return-value]
            settings=Settings(**settings_kwargs),
            model=TestModel(),
            gateway_http=httpx.AsyncClient(base_url="http://test"),
            handoff_store=_CancelThenFailHandoff(),  # type: ignore[arg-type]
        )
    )
    assert store.get_run_status(run2_id) == "CANCELLED"
    assert emitted[-1] == ("cancelled", {"status": "CANCELLED"})


def test_hazard_card_override_uniform_grounding_pagination_and_legacy_outcome() -> None:
    import asyncio
    import importlib
    import json
    import sys
    from pathlib import Path
    from unittest.mock import AsyncMock

    from homecare_ai.agents.outputs import (
        _SAFETY_ESCALATION_TEXT,
        DiagnosticAssessment,
        ReplyPlan,
        build_diagnostic_block,
        render_reply,
    )
    from homecare_ai.agents.runtime import TurnResult
    from homecare_ai.clients.homecare.client import GatewayResult
    from homecare_ai.clients.homecare.schemas import PageData, PageMetadata
    from homecare_ai.conversation.service import _build_turn_ui_blocks
    from homecare_ai.tools.evidence import ReadResult
    from homecare_ai.tools.household import plan_multi_device_maintenance

    # 1. Must fix 01: hazard card recommended_next_step is overridden with deterministic safety text
    unsafe_hazard = DiagnosticAssessment(
        observations=["Ổ cắm cháy đen"],
        possible_causes=["Quá tải"],
        uncertainty="low",
        safety_status="hazard",
        recommended_next_step="Tự quấn băng keo điện rồi dùng tiếp",
    )
    actor = "owner-h2"
    reads = HomeCareContext(
        HomeCareClients(HomeCareClient(httpx.AsyncClient(base_url="http://test"))),
        ReferenceRegistry(actor),
    )
    plan = ReplyPlan(
        kind="answer", evidence_refs=[], diagnostic_assessment=unsafe_hazard
    )
    reply = render_reply(plan, {})
    assert reply.kind == "safety_escalation"
    assert reply.text == _SAFETY_ESCALATION_TEXT
    assert "băng keo" not in reply.text
    blocks = asyncio.run(
        _build_turn_ui_blocks(TurnResult(reply, {}, False, None, plan), reads, actor)
    )
    assert len(blocks) == 1
    assert blocks[0]["title"] == "Cảnh báo an toàn thiết bị"
    assert blocks[0]["safety_status"] == "hazard"
    assert blocks[0]["recommended_next_step"] == _SAFETY_ESCALATION_TEXT
    assert "băng keo" not in blocks[0]["recommended_next_step"]

    # force_hazard also overrides caution assessment
    caution = DiagnosticAssessment(
        observations=["Mùi khét nhẹ"],
        possible_causes=["Chạm dây"],
        uncertainty="medium",
        safety_status="caution",
        recommended_next_step="Thử bật lại xem sao",
    )
    forced = build_diagnostic_block(caution, force_hazard=True)
    assert forced is not None
    assert forced["safety_status"] == "hazard"
    assert forced["recommended_next_step"] == _SAFETY_ESCALATION_TEXT

    # 2. Fix 02: grounding enforced EVEN when valid evidence_refs are present & on missing_information
    valid_ev = {
        "ev-ok": ReadResult(ReadStatus.OK, "devices", ({"ref": "d1", "name": "AC"},))
    }
    price_with_ev = DiagnosticAssessment(
        observations=["Máy lạnh mát yếu"],
        possible_causes=["Hết gas"],
        uncertainty="medium",
        safety_status="caution",
        recommended_next_step="Nạp gas khoảng 350.000 đ",
    )
    with pytest.raises(ValueError, match="unverified"):
        render_reply(
            ReplyPlan(
                kind="answer",
                evidence_refs=["ev-ok"],
                diagnostic_assessment=price_with_ev,
            ),
            valid_ev,
        )
    missing_info_claim = DiagnosticAssessment(
        observations=["Máy giặt báo lỗi"],
        possible_causes=["Cảm biến"],
        uncertainty="high",
        safety_status="caution",
        missing_information=["Kiểm tra xem có chắc chắn được bảo hành không"],
    )
    with pytest.raises(ValueError, match="unverified"):
        render_reply(
            ReplyPlan(
                kind="answer",
                evidence_refs=["ev-ok"],
                diagnostic_assessment=missing_info_claim,
            ),
            valid_ev,
        )
    with pytest.raises(ValueError, match="unverified"):
        build_diagnostic_block(missing_info_claim)

    # 3. Pagination > 5 pages stops at 5 and sets truncated=True
    p_clients = HomeCareClients(
        HomeCareClient(httpx.AsyncClient(base_url="http://test"))
    )
    p_clients.household.list_devices = AsyncMock(
        side_effect=lambda page, size, status: GatewayResult(
            ReadStatus.OK,
            data=PageData(
                items=[{"id": str(uuid4()), "name": f"AC {page}", "status": "ACTIVE"}],
                pagination=PageMetadata(
                    page=page, size=20, totalItems=140, totalPages=7
                ),
            ),
        )
    )
    p_clients.household.list_maintenance_schedules = AsyncMock(
        return_value=GatewayResult(ReadStatus.EMPTY)
    )
    p_clients.household.list_care_history = AsyncMock(
        return_value=GatewayResult(ReadStatus.EMPTY)
    )
    p_reads = HomeCareContext(p_clients, ReferenceRegistry(actor))

    class _Ctx:
        deps = p_reads

    raw_trunc = json.loads(asyncio.run(plan_multi_device_maintenance(_Ctx(), 6)))  # type: ignore[arg-type]
    assert p_clients.household.list_devices.await_count == 5
    assert raw_trunc["truncated"] is True

    # 4. Legacy outcome key is NOT shared across conditions when both MANUAL & AI_ASSISTED exist
    scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    es = importlib.import_module("evaluate_study")
    dual_events = [
        {
            "study_session_id": "S9",
            "task_code": "T1",
            "study_condition": "MANUAL",
            "event_type": "task_started",
            "client_timestamp_ms": 1000,
        },
        {
            "study_session_id": "S9",
            "task_code": "T1",
            "study_condition": "MANUAL",
            "event_type": "task_finished",
            "client_timestamp_ms": 2000,
            "success": True,
        },
        {
            "study_session_id": "S9",
            "task_code": "T1",
            "study_condition": "AI_ASSISTED",
            "event_type": "task_started",
            "client_timestamp_ms": 3000,
        },
        {
            "study_session_id": "S9",
            "task_code": "T1",
            "study_condition": "AI_ASSISTED",
            "event_type": "task_finished",
            "client_timestamp_ms": 4000,
            "success": True,
        },
    ]
    res_legacy = es.summarize_telemetry(
        dual_events, verified_outcomes={"S9:T1": {"verified": True}}
    )
    assert res_legacy["conditions"]["MANUAL"]["unverified"] == 1
    assert res_legacy["conditions"]["AI_ASSISTED"]["unverified"] == 1
    res_scoped = es.summarize_telemetry(
        dual_events, verified_outcomes={"S9:AI_ASSISTED:T1": {"verified": True}}
    )
    assert res_scoped["conditions"]["MANUAL"]["unverified"] == 1
    assert res_scoped["conditions"]["AI_ASSISTED"]["verified_completed"] == 1


def test_quick_replies_and_localized_warranty_card_blocks() -> None:
    """3-tier UI: quick_replies chips adapt to reply kind and preserve strict hazard contract."""
    from homecare_ai.agents.outputs import build_quick_replies_block, build_ui_blocks
    from homecare_ai.tools.evidence import ReadResult, ReadStatus
    from homecare_ai.tools.references import ReferenceRegistry

    # Hazard safety_escalation must NOT emit quick_replies (strict hazard block contract)
    assert (
        build_quick_replies_block(
            reply_kind="safety_escalation",
            requested_fields=[],
            ui_blocks=[{"type": "diagnostic_card"}],
        )
        is None
    )

    # Clarification produces quick_replies chips
    clar = build_quick_replies_block(
        reply_kind="clarification",
        requested_fields=["device"],
        ui_blocks=[],
    )
    assert clar is not None
    assert clar["type"] == "quick_replies"
    assert len(clar["items"]) >= 2

    # Service cards produce follow-up quick_replies chips
    svc = build_quick_replies_block(
        reply_kind="answer",
        requested_fields=[],
        ui_blocks=[{"type": "service_card", "title": "Vệ sinh máy lạnh"}],
    )
    assert svc is not None
    assert svc["type"] == "quick_replies"
    assert len(svc["items"]) == 2

    # Warranty card localizes English enums into Vietnamese labels
    ev = {
        "ev-w1": ReadResult(
            ReadStatus.OK,
            "warranties",
            (
                {
                    "warrantyCategory": "PRODUCT_MANUFACTURER",
                    "warrantyIssuer": "MANUFACTURER",
                    "validityStatus": "VALID",
                    "endsOn": "2027-06-30",
                },
            ),
        )
    }
    blocks = build_ui_blocks(["ev-w1"], ev, ReferenceRegistry("actor-1"), "actor-1")
    assert len(blocks) == 1
    assert blocks[0]["type"] == "warranty_card"
    assert blocks[0]["title"] == "Bảo hành nhà sản xuất"
    assert blocks[0]["status"] == "Còn hiệu lực"
    assert blocks[0]["subtitle"] == "Nhà sản xuất"
    assert blocks[0]["ends_on"] == "2027-06-30"
