import json
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.models.test import TestModel
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.config import Settings
from homecare_ai.conversation.repository import Base, ConversationStore
from homecare_ai.conversation.schemas import TurnInput, UiBlock
from homecare_ai.conversation.service import ConversationService, _parse_ui_blocks
from homecare_ai.tools.references import ReferenceRegistry


@pytest.mark.asyncio
async def test_conversation_service_resumes_native_pydantic_history() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    service = ConversationService(
        Settings.model_construct(),
        TestModel(call_tools=[], custom_output_args={"kind": "unavailable"}),
        store,
    )

    async def fail_if_requested(request: Request) -> Response:
        if request.url.path == "/api/v1/service-categories":
            return Response(200, json={"success": True, "data": []})
        raise AssertionError("the test turn does not need a HomeCare read")

    async with AsyncClient(
        transport=MockTransport(fail_if_requested), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        conversation = await service.create("customer-1")
        await service.process_turn(
            "customer-1",
            conversation.id,
            TurnInput(
                message_id=uuid4(), expected_version=0, message="Check my device"
            ),
            deps,
        )
        await service.process_turn(
            "customer-1",
            conversation.id,
            TurnInput(
                message_id=uuid4(), expected_version=1, message="And its warranty?"
            ),
            deps,
        )

    raw_history = store.history("customer-1", conversation.id)
    assert raw_history is not None
    messages = ModelMessagesTypeAdapter.validate_python(raw_history)
    serialized = json.dumps(raw_history, ensure_ascii=False)
    assert "Check my device" in serialized
    assert "And its warranty?" in serialized
    assert len(messages) >= 4
    engine.dispose()


@pytest.mark.asyncio
async def test_diagnostic_sources_survive_serialization_persistence_and_history_reload() -> (
    None
):
    """AI10 & AI11: diagnostic_card with two verified sources survives validation, persistence, and reload."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    service = ConversationService(
        Settings.model_construct(),
        TestModel(call_tools=[], custom_output_args={"kind": "unavailable"}),
        store,
    )

    conv = await service.create("customer-cite")
    msg_id = uuid4()
    _status, claimed = store.claim(
        "customer-cite",
        conv.id,
        msg_id,
        0,
        "Máy lạnh báo lỗi U4",
        address_id=None,
        fingerprint="fp-cite-1",
    )
    assert claimed is not None

    two_sources = [
        {
            "title": "Service Manual Error Code U4",
            "url": "https://docs.example.org/manuals/u4-signal-fault",
            "publisher": "docs.example.org",
            "excerpt": "Error code U4 indicates a communication fault between indoor and outdoor units.",
            "retrieved_at": "2026-12-27T12:00:00Z",
            "applicable_models": "FTKF25",
            "official_source": False,
        },
        {
            "title": "Troubleshooting Guide U4 Wiring Check",
            "url": "https://repair-ref.example.net/guides/ac-u4-check",
            "publisher": "repair-ref.example.net",
            "excerpt": "Inspect interconnecting control wiring and power supply to the outdoor PCB.",
            "retrieved_at": "2026-12-27T12:00:00Z",
            "applicable_models": None,
            "official_source": False,
        },
    ]
    diag_block = {
        "type": "diagnostic_card",
        "title": "Đánh giá sơ bộ thiết bị",
        "observations": ["Mã lỗi U4 hiển thị trên dàn lạnh"],
        "possible_causes": ["Lỗi truyền tín hiệu giữa dàn lạnh và dàn nóng"],
        "uncertainty": "medium",
        "safety_status": "needs_professional_inspection",
        "missing_information": ["Model đầy đủ trên tem máy"],
        "recommended_next_step": "Liên hệ kỹ thuật viên kiểm tra dây tín hiệu.",
        "sources": two_sources,
    }
    saved = store.finish(
        "customer-cite",
        conv.id,
        msg_id,
        "Đánh giá sơ bộ thiết bị",
        {"architecture": "multi_agent_1x3"},
        False,
        None,
        {
            "kind": "answer",
            "requested_fields": [],
            "evidence_refs": [],
            "ui_blocks": [diag_block],
        },
    )
    assert saved is True

    # 1. Direct UiBlock validation & JSON round-trip (AI10)
    validated = UiBlock.model_validate(diag_block)
    assert validated.sources is not None
    assert len(validated.sources) == 2
    assert (
        validated.sources[0].url == "https://docs.example.org/manuals/u4-signal-fault"
    )
    assert validated.sources[0].applicable_models == "FTKF25"
    assert validated.sources[0].official_source is False
    assert (
        validated.sources[1].url == "https://repair-ref.example.net/guides/ac-u4-check"
    )

    # 2. Run response reload (GET /runs/{run_id})
    run_view = await service.get_run("customer-cite", conv.id, UUID(claimed.id))
    assert run_view is not None
    assert len(run_view.ui_blocks) == 1
    assert run_view.ui_blocks[0].sources is not None
    assert len(run_view.ui_blocks[0].sources) == 2
    assert [s.url for s in run_view.ui_blocks[0].sources] == [
        "https://docs.example.org/manuals/u4-signal-fault",
        "https://repair-ref.example.net/guides/ac-u4-check",
    ]

    # 3. Conversation history reload (GET /messages) (AI11)
    history_view = await service.list_messages("customer-cite", conv.id)
    assert history_view is not None
    assert len(history_view.items) == 1
    reloaded_block = history_view.items[0].ui_blocks[0]
    assert reloaded_block.type == "diagnostic_card"
    assert reloaded_block.sources is not None
    assert len(reloaded_block.sources) == 2
    assert reloaded_block.sources[0].publisher == "docs.example.org"
    assert reloaded_block.sources[1].excerpt is not None
    engine.dispose()


def test_historical_ui_blocks_without_sources_remain_backward_compatible() -> None:
    """AI12: historical diagnostic_card and non-diagnostic cards without sources parse cleanly."""
    legacy_blocks = [
        {
            "type": "diagnostic_card",
            "title": "Đánh giá sơ bộ thiết bị",
            "observations": ["Dàn lạnh kém mát"],
            "possible_causes": ["Lưới lọc bụi bẩn"],
            "uncertainty": "medium",
            "safety_status": "safe",
        },
        {
            "type": "service_card",
            "title": "Vệ sinh máy lạnh",
            "subtitle": "Điện Lạnh Gia Đình",
            "price_type": "FIXED",
            "price_vnd": 250000,
        },
    ]
    parsed = _parse_ui_blocks(legacy_blocks)
    assert len(parsed) == 2
    assert parsed[0].type == "diagnostic_card"
    assert parsed[0].sources is None
    assert parsed[1].type == "service_card"
    assert parsed[1].sources is None
