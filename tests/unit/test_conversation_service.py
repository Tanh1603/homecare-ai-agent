import json
from uuid import uuid4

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
from homecare_ai.conversation.schemas import TurnInput
from homecare_ai.conversation.service import ConversationService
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
