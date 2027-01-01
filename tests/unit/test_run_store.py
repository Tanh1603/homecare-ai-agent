from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from homecare_ai.conversation.repository import (
    Base,
    ClaimStatus,
    ConversationRow,
    ConversationStore,
    RunOutboxRow,
    TurnRow,
)
from homecare_ai.conversation.schemas import TurnInput


def test_enqueue_run_is_atomic_idempotent_and_owner_scoped() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    store = ConversationStore(sessions)
    conversation = store.create("customer-1")
    cid = UUID(conversation.id)
    mid = uuid4()
    turn = TurnInput(message_id=mid, expected_version=0, message="Kiểm tra máy lạnh")
    context = {"reply_plan": {"kind": "answer", "evidence_refs": ["e1"]}}

    status, first = store.enqueue_run("customer-1", cid, turn, context)
    replay_status, replay = store.enqueue_run("customer-1", cid, turn, context)
    changed = TurnInput(message_id=mid, expected_version=0, message="Tin nhắn khác")
    changed_status, _ = store.enqueue_run("customer-1", cid, changed, context)
    foreign_status, _ = store.enqueue_run("customer-2", cid, turn, context)

    assert status is ClaimStatus.CLAIMED
    assert first is not None and first.status == "QUEUED"
    assert replay_status is ClaimStatus.REPLAY
    assert replay is not None and replay.id == first.id
    assert changed_status is ClaimStatus.CONFLICT
    assert foreign_status is ClaimStatus.INACCESSIBLE
    with sessions() as db:
        turns = db.scalars(select(TurnRow)).all()
        outbox = db.scalars(select(RunOutboxRow)).all()
    assert len(turns) == len(outbox) == 1
    assert outbox[0].run_id == first.id
    engine.dispose()


def test_worker_claim_and_finalization_are_single_owner() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conversation = store.create("customer-1")
    _, queued = store.enqueue_run(
        "customer-1",
        UUID(conversation.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Xin chào"),
        {"reply_plan": {"kind": "answer"}},
    )
    assert queued is not None

    claimed = store.claim_run(UUID(queued.id), "worker-a", lease_seconds=60)
    assert claimed is not None and claimed.status == "RUNNING"
    assert store.claim_run(UUID(queued.id), "worker-b", lease_seconds=60) is None
    assert (
        store.finish_run(
            UUID(queued.id), "worker-b", "Sai worker", lease_epoch=claimed.lease_epoch
        )
        is False
    )
    assert (
        store.finish_run(
            UUID(queued.id), "worker-a", "Xin chào", lease_epoch=claimed.lease_epoch
        )
        is True
    )
    assert (
        store.finish_run(
            UUID(queued.id), "worker-a", "Lặp lại", lease_epoch=claimed.lease_epoch
        )
        is False
    )
    finished = store.get_turn("customer-1", UUID(conversation.id), UUID(queued.id))
    assert finished is not None and finished.status == "COMPLETED"
    assert finished.reply == "Xin chào"
    engine.dispose()


def test_queued_cancellation_and_outbox_publication_are_idempotent() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conversation = store.create("customer-1")
    cid = UUID(conversation.id)
    _, queued = store.enqueue_run(
        "customer-1",
        cid,
        TurnInput(message_id=uuid4(), expected_version=0, message="Xin chào"),
        {},
    )
    assert queued is not None
    pending = store.pending_publications(10)
    assert len(pending) == 1 and pending[0].run_id == queued.id
    assert store.mark_published(UUID(pending[0].id)) is True
    assert store.pending_publications(10) == []
    assert store.cancel_run("customer-2", cid, UUID(queued.id)) is None
    cancelled = store.cancel_run("customer-1", cid, UUID(queued.id))
    assert cancelled is not None and cancelled.status == "CANCELLED"
    again = store.cancel_run("customer-1", cid, UUID(queued.id))
    assert again is not None and again.status == "CANCELLED"
    assert store.claim_run(UUID(queued.id), "worker-a", lease_seconds=60) is None
    engine.dispose()


def test_expired_queued_run_cannot_execute_after_new_turn() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    store = ConversationStore(sessions)
    conversation = store.create("customer-1")
    cid = UUID(conversation.id)
    _, queued = store.enqueue_run(
        "customer-1",
        cid,
        TurnInput(message_id=uuid4(), expected_version=0, message="Lượt cũ"),
        {},
    )
    assert queued is not None
    with sessions.begin() as db:
        row = db.get(ConversationRow, conversation.id)
        assert row is not None
        row.busy_until = datetime.now(UTC) - timedelta(seconds=1)

    status, newer = store.claim("customer-1", cid, uuid4(), 1, "Lượt mới")

    assert status is ClaimStatus.CLAIMED and newer is not None
    old = store.get_turn("customer-1", cid, UUID(queued.id))
    assert old is not None and old.status == "FAILED"
    assert store.claim_run(UUID(queued.id), "late-worker", lease_seconds=60) is None
    assert store.pending_publications(10) == []
    engine.dispose()


def test_expired_worker_lease_is_failed_without_regeneration() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    store = ConversationStore(sessions)
    conversation = store.create("customer-1")
    cid = UUID(conversation.id)
    _, queued = store.enqueue_run(
        "customer-1",
        cid,
        TurnInput(message_id=uuid4(), expected_version=0, message="Xin chào"),
        {"source_text": "Xin chào"},
    )
    assert queued is not None
    claimed = store.claim_run(UUID(queued.id), "worker-a", lease_seconds=1)
    assert claimed is not None
    with sessions.begin() as db:
        row = db.get(TurnRow, queued.id)
        assert row is not None
        row.lease_until = datetime.now(UTC) - timedelta(seconds=1)
    assert store.expire_stale_runs() == 1
    assert store.claim_run(UUID(queued.id), "worker-b", lease_seconds=60) is None
    expired = store.get_turn("customer-1", cid, UUID(queued.id))
    assert expired is not None and expired.status == "FAILED"
    engine.dispose()
