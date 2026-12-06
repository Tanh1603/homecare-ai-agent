from datetime import UTC, datetime, timedelta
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
    ConversationRow,
    ConversationStore,
    TurnRow,
    bound_reply,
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


def test_fingerprint_includes_address_id_lease_recovery_and_new_task_reset() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    store = ConversationStore(sessions)
    conversation = store.create("customer-1", "B")
    cid = UUID(conversation.id)
    addr1 = uuid4()
    addr2 = uuid4()
    msg1 = uuid4()

    status, _ = store.claim("customer-1", cid, msg1, 0, "Check", address_id=addr1)
    assert status is ClaimStatus.CLAIMED
    assert (
        store.claim("customer-1", cid, msg1, 0, "Check", address_id=addr2)[0]
        is ClaimStatus.CONFLICT
    )

    # Simulate crashed worker with expired lease -> second claim reclaims cleanly.
    with sessions.begin() as db:
        row = db.get(ConversationRow, str(cid))
        assert row is not None
        row.busy_until = datetime.now(UTC) - timedelta(seconds=5)

    status2, turn2 = store.claim("customer-1", cid, uuid4(), 1, "Recover after crash")
    assert status2 is ClaimStatus.CLAIMED
    assert turn2 is not None
    with sessions() as db:
        first_turn = db.query(TurnRow).filter(TurnRow.message_id == str(msg1)).one()
        assert first_turn.status == "FAILED"

    assert store.finish(
        "customer-1",
        cid,
        UUID(turn2.message_id),
        "Cần chọn thiết bị",
        {"requests": 2, "input_tokens": 100, "output_tokens": 50, "tool_calls": 1},
        reply_meta={"kind": "clarification", "requested_fields": ["device"]},
    )
    # Clarification cannot transition to a new task ledger yet
    assert (
        store.claim("customer-1", cid, uuid4(), 2, "Start over", new_task=True)[0]
        is ClaimStatus.CONFLICT
    )

    msg3 = uuid4()
    assert store.claim("customer-1", cid, msg3, 2, "My AC")[0] is ClaimStatus.CLAIMED
    assert store.finish(
        "customer-1",
        cid,
        msg3,
        "Đã kiểm tra xong",
        {"requests": 1, "input_tokens": 40, "output_tokens": 20, "tool_calls": 0},
        reply_meta={"kind": "answer", "evidence_refs": ["ev-1"]},
    )

    msg4 = uuid4()
    status4, turn4 = store.claim("customer-1", cid, msg4, 3, "New task", new_task=True)
    assert status4 is ClaimStatus.CLAIMED
    assert turn4 is not None
    assert turn4.task_id != turn2.task_id
    assert store.sum_usage("customer-1", cid, turn4.task_id) == {
        "requests": 0,
        "total_tokens": 0,
        "tool_calls": 0,
    }
    engine.dispose()


def test_bound_reply_trims_cleanly_at_word_boundary() -> None:
    text = ("word " * 25).strip()
    bounded = bound_reply(text, limit=30)
    assert len(bounded) <= 30
    assert bounded.endswith("…")
    assert not bounded.startswith("word word w…")


def test_expired_lease_recovery_allows_new_task_transition() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    store = ConversationStore(sessions)
    conv = store.create("customer-1", "B")
    cid = UUID(conv.id)
    msg1 = uuid4()

    assert store.claim("customer-1", cid, msg1, 0, "Turn 1")[0] is ClaimStatus.CLAIMED
    with sessions.begin() as db:
        row = db.get(ConversationRow, str(cid))
        assert row is not None
        first_task = row.active_task_id
        row.busy_until = datetime.now(UTC) - timedelta(seconds=5)

    msg2 = uuid4()
    pre_status, _ = store.preflight(
        "customer-1", cid, msg2, 1, "Start fresh task", new_task=True
    )
    assert pre_status is ClaimStatus.CLAIMED
    claim_status, turn2 = store.claim(
        "customer-1", cid, msg2, 1, "Start fresh task", new_task=True
    )
    assert claim_status is ClaimStatus.CLAIMED
    assert turn2 is not None
    assert turn2.task_id != first_task
    with sessions() as db:
        stale = db.query(TurnRow).filter(TurnRow.message_id == str(msg1)).one()
        assert stale.status == "FAILED"
    engine.dispose()
