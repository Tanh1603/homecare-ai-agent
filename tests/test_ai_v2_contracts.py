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

from homecare_ai.agents.outputs import (
    ReplyPlan,
    build_saved_address_blocks,
    build_ui_blocks,
    render_reply,
)
from homecare_ai.agents.streaming_reply import stream_direct_verified_reply
from homecare_ai.auth import AuthenticatedActor
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.config import Settings
from homecare_ai.conversation.api import router as ai_router
from homecare_ai.conversation.repository import (
    Base,
    ConversationStore,
    StudyTelemetryRow,
)
from homecare_ai.conversation.service import ConversationService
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
    assert "4,8/5 (120 đánh giá)" in reply.text
    assert "mở thẻ bên dưới" in reply.text


def test_direct_streaming_reconstructs_exact_text_without_llm() -> None:
    source = (
        "Mình tìm thấy dịch vụ Vệ sinh máy lạnh treo tường — Đơn vị: Điện lạnh HomeCare.\n"
        "Giá cố định: 150.000 đ · Thời lượng: 60 phút · Đánh giá: 4,8/5 (120 đánh giá).\n"
        "Bạn có thể mở thẻ bên dưới để tiếp tục đặt lịch."
    )

    async def _collect() -> list[str]:
        return [
            chunk async for chunk in stream_direct_verified_reply(source, chunk_size=40)
        ]

    chunks = asyncio.run(_collect())
    assert len(chunks) >= 3
    assert "".join(chunks) == source

    with pytest.raises(ValueError, match="invalid source text"):
        asyncio.run(stream_direct_verified_reply("").__anext__())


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
        "ai_condition": "B",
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
                            "event_type": "native_handoff_opened",
                            "study_condition": "AI_ASSISTED",
                            "study_session_id": "sess-001",
                            "task_code": "T1_BOOK_AC_CLEAN",
                            "action_name": "open_service_detail",
                            "duration_ms": 12500,
                            "success": True,
                            "metadata": {"card_type": "service_card"},
                        },
                    ]
                },
            )
            assert ok.status_code == 202
            assert ok.json()["data"]["accepted"] == 2

            # Reject PII-like metadata keys
            bad_pii = await client.post(
                "/api/v1/ai/telemetry/events",
                headers=headers,
                json={
                    "events": [
                        {
                            "event_type": "user_action",
                            "study_condition": "MANUAL",
                            "study_session_id": "sess-001",
                            "task_code": "T1_BOOK_AC_CLEAN",
                            "metadata": {"customer_phone": "0909123456"},
                        }
                    ]
                },
            )
            assert bad_pii.status_code == 422

    asyncio.run(_exercise())

    with sessions() as session:
        rows = session.scalars(select(StudyTelemetryRow)).all()
        assert len(rows) == 2
        assert {r.event_type for r in rows} == {"task_started", "native_handoff_opened"}
        assert all(r.owner_id == "user-study" for r in rows)
