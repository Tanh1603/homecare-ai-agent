from uuid import UUID, uuid4

from pydantic_ai.messages import (
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from homecare_ai.conversation.repository import (
    Base,
    ClaimStatus,
    ConversationStore,
)


def test_message_id_replays_only_for_identical_content() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conversation = store.create("customer-1", "B")
    message_id = uuid4()

    status, first = store.claim(
        "customer-1",
        UUID(conversation.id),
        message_id,
        0,
        "Where is my booking?",
    )
    replay_status, replay = store.claim(
        "customer-1",
        UUID(conversation.id),
        message_id,
        0,
        "Where is my booking?",
    )
    changed_status, changed = store.claim(
        "customer-1",
        UUID(conversation.id),
        message_id,
        0,
        "Different content",
    )

    assert status is ClaimStatus.CLAIMED
    assert first is not None
    assert replay_status is ClaimStatus.REPLAY
    assert replay is not None and replay.id == first.id
    assert changed_status is ClaimStatus.CONFLICT
    assert changed is None
    engine.dispose()


def test_native_pydantic_message_history_round_trips_per_turn() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conversation = store.create("customer-1", "B")
    conversation_id = UUID(conversation.id)
    message_id = uuid4()
    messages = [
        ModelRequest(parts=[UserPromptPart(content="Hello")]),
        ModelResponse(parts=[TextPart(content="Xin chào")]),
    ]
    serialized = ModelMessagesTypeAdapter.dump_python(messages, mode="json")

    status, _ = store.claim("customer-1", conversation_id, message_id, 0, "Hello")
    assert status is ClaimStatus.CLAIMED
    assert store.finish(
        "customer-1",
        conversation_id,
        message_id,
        "Xin chào",
        {},
        message_history=serialized,
    )

    history = store.history("customer-1", conversation_id)
    assert history == serialized
    assert ModelMessagesTypeAdapter.validate_python(history) == messages
    engine.dispose()
