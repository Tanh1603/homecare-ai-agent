from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from homecare_ai.conversation.repository import Base, ConversationStore
from homecare_ai.conversation.schemas import TurnInput
from homecare_ai.worker import process_run


class FakeEvents:
    def __init__(self):
        self.events = []

    async def append(self, run_id, event, data):
        self.events.append((run_id, event, data))
        return f"1-{len(self.events)}"


@pytest.mark.asyncio
async def test_worker_generates_once_and_persists_exact_stream(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'worker.db').as_posix()}")
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conversation = store.create("owner", "B")
    _, queued = store.enqueue_run(
        "owner",
        UUID(conversation.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Hi"),
        {
            "source_text": "Xin chào",
            "reply_kind": "answer",
            "usage": {},
            "message_history": [],
            "issued_refs": {},
        },
    )
    assert queued is not None
    calls = 0

    async def writer(source):
        nonlocal calls
        calls += 1
        yield "Xin "
        yield "chào"

    events = FakeEvents()
    await process_run(store, cast(Any, events), UUID(queued.id), "worker-a", writer)
    await process_run(store, cast(Any, events), UUID(queued.id), "worker-b", writer)
    assert calls == 1
    assert [event for _, event, _ in events.events] == [
        "status",
        "delta",
        "delta",
        "done",
    ]
    finished = store.get_turn("owner", UUID(conversation.id), UUID(queued.id))
    assert finished is not None and finished.status == "COMPLETED"
    assert finished.reply == "Xin chào"
    engine.dispose()


@pytest.mark.asyncio
async def test_active_cancellation_prevents_successful_message(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'cancel.db').as_posix()}")
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conversation = store.create("owner", "B")
    cid = UUID(conversation.id)
    _, queued = store.enqueue_run(
        "owner",
        cid,
        TurnInput(message_id=uuid4(), expected_version=0, message="Hi"),
        {"source_text": "Xin chào"},
    )
    assert queued is not None

    async def writer(source):
        yield "Xin "
        store.cancel_run("owner", cid, UUID(queued.id))
        yield "chào"

    events = FakeEvents()
    await process_run(store, cast(Any, events), UUID(queued.id), "worker-a", writer)
    finished = store.get_turn("owner", cid, UUID(queued.id))
    assert finished is not None and finished.status == "CANCELLED"
    assert finished.reply is None
    assert events.events[-1][1] == "cancelled"
    engine.dispose()
