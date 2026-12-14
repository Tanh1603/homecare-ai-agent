"""Real disposable PostgreSQL/RabbitMQ plus namespaced Redis backend path."""

import asyncio
import os
from typing import Any, cast
from uuid import UUID, uuid4

import aio_pika
import pytest
from redis.asyncio import Redis
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from homecare_ai.agents.model import create_model
from homecare_ai.agents.streaming_reply import stream_verified_reply
from homecare_ai.config import Settings
from homecare_ai.conversation.repository import Base, ConversationStore
from homecare_ai.conversation.schemas import TurnInput
from homecare_ai.queue import declare_run_queue, publish_pending_runs
from homecare_ai.stream import RunEventStream
from homecare_ai.worker import process_run


@pytest.mark.asyncio
async def test_real_postgres_rabbit_redis_duplicate_delivery_and_replay() -> None:
    pg_url = os.getenv("AI_TEST_POSTGRES_URL")
    rabbit_url = os.getenv("AI_TEST_RABBITMQ_URL")
    if not pg_url or not rabbit_url:
        pytest.skip("Disposable AI_TEST_POSTGRES_URL and AI_TEST_RABBITMQ_URL required")
    parsed = make_url(pg_url)
    assert parsed.database == "ai_test" and parsed.host in {"127.0.0.1", "localhost"}
    engine = create_engine(pg_url)
    Base.metadata.create_all(engine)  # Disposable test DB only; no Alembic task.
    store = ConversationStore(sessionmaker(bind=engine))
    conversation = store.create("integration-owner", "B")
    cid = UUID(conversation.id)
    message = TurnInput(message_id=uuid4(), expected_version=0, message="Xin chào")
    _, queued = store.enqueue_run(
        "integration-owner",
        cid,
        message,
        {
            "source_text": "Xin chào",
            "reply_kind": "answer",
            "usage": {},
            "message_history": [],
            "issued_refs": {},
        },
    )
    assert queued is not None
    run_id = UUID(queued.id)
    rabbit = await aio_pika.connect_robust(rabbit_url)
    redis_url = os.getenv("AI_TEST_REDIS_URL", "redis://127.0.0.1:6379/0")
    redis = Redis.from_url(redis_url, decode_responses=False)
    events = RunEventStream(redis, terminal_ttl_seconds=3600)
    try:
        channel = await rabbit.channel(publisher_confirms=True)
        queue = await declare_run_queue(channel)
        await queue.purge()  # Disposable broker only.
        assert await publish_pending_runs(store, channel.default_exchange) >= 1
        # A confirmed publish before outbox marking can be delivered twice.
        await channel.default_exchange.publish(
            aio_pika.Message(
                body=str(run_id).encode(),
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            ),
            routing_key="ai.runs",
        )
        first = await queue.get(timeout=5)
        while first.body.decode() != str(run_id):
            await first.ack()  # A prior interrupted invocation in this disposable DB.
            first = await queue.get(timeout=5)
        second = await queue.get(timeout=5)
        assert first.body.decode() == second.body.decode() == str(run_id)
        calls = 0

        async def writer(source):
            nonlocal calls
            calls += 1
            yield "Xin "
            await asyncio.sleep(0.01)
            yield "chào"

        async with first.process(requeue=False), second.process(requeue=False):
            await asyncio.gather(
                process_run(store, events, run_id, "worker-a", writer),
                process_run(store, events, run_id, "worker-b", writer),
            )
        assert calls == 1
        saved = store.get_turn("integration-owner", cid, run_id)
        assert saved is not None and saved.status == "COMPLETED"
        assert saved.reply == "Xin chào"
        replay = await events.read_after(run_id, "0-0", block_ms=1)
        assert [item.event for item in replay] == ["status", "delta", "delta", "done"]
        assert (
            "".join(item.data["text"] for item in replay if item.event == "delta")
            == saved.reply
        )
        suffix = await events.read_after(run_id, replay[1].id, block_ms=1)
        assert [item.event for item in suffix] == ["delta", "done"]
    finally:
        await redis.delete(events.key(run_id))
        await redis.aclose()
        await rabbit.close()
        engine.dispose()


@pytest.mark.asyncio
async def test_real_model_worker_emits_validated_deltas() -> None:
    pg_url = os.getenv("AI_TEST_POSTGRES_URL")
    if not pg_url or os.getenv("AI_TEST_OLLAMA") != "1":
        pytest.skip("Disposable AI test database and local Ollama required")
    parsed = make_url(pg_url)
    assert parsed.database == "ai_test" and parsed.host in {"127.0.0.1", "localhost"}
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        llm_provider="ollama",
        llm_model="qwen3.5:9b",
        llm_base_url="http://127.0.0.1:11434/v1",
        llm_timeout_seconds=90,
    )
    model = create_model(settings)
    source = "Xin chào. Tôi có thể giúp bạn kiểm tra thông tin thiết bị đã lưu trong HomeCare."
    engine = create_engine(pg_url)
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    conversation = store.create("model-owner", "B")
    cid = UUID(conversation.id)
    _, queued = store.enqueue_run(
        "model-owner",
        cid,
        TurnInput(message_id=uuid4(), expected_version=0, message="Chào"),
        {
            "source_text": source,
            "reply_kind": "answer",
            "usage": {},
            "message_history": [],
            "issued_refs": {},
        },
    )
    assert queued is not None
    run_id = UUID(queued.id)
    redis_url = os.getenv("AI_TEST_REDIS_URL", "redis://127.0.0.1:6379/0")
    redis = Redis.from_url(redis_url, decode_responses=False)
    events = RunEventStream(redis, terminal_ttl_seconds=3600)

    async def writer(text):
        async for delta in stream_verified_reply(settings, model, text):
            yield delta

    try:
        await process_run(
            store, events, run_id, "real-model-worker", writer, lease_seconds=120
        )
        saved = store.get_turn("model-owner", cid, run_id)
        assert (
            saved is not None and saved.status == "COMPLETED" and saved.reply == source
        )
        replay = await events.read_after(run_id, "0-0", block_ms=1)
        deltas = [item.data["text"] for item in replay if item.event == "delta"]
        assert len(deltas) > 1 and "".join(deltas) == source
        assert replay[-1].event == "done"
    finally:
        await redis.delete(events.key(run_id))
        await redis.aclose()
        engine.dispose()


@pytest.mark.asyncio
async def test_two_workers_finish_independent_runs_and_reconcile_missing_terminal_event() -> (
    None
):
    pg_url = os.getenv("AI_TEST_POSTGRES_URL")
    if not pg_url:
        pytest.skip("Disposable AI test database required")
    parsed = make_url(pg_url)
    assert parsed.database == "ai_test" and parsed.host in {"127.0.0.1", "localhost"}
    engine = create_engine(pg_url)
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    redis_url = os.getenv("AI_TEST_REDIS_URL", "redis://127.0.0.1:6379/0")
    redis = Redis.from_url(redis_url, decode_responses=False)
    events = RunEventStream(redis, terminal_ttl_seconds=3600)
    runs = []
    for owner in ("owner-a", "owner-b"):
        conversation = store.create(owner, "B")
        cid = UUID(conversation.id)
        _, queued = store.enqueue_run(
            owner,
            cid,
            TurnInput(message_id=uuid4(), expected_version=0, message="Chào"),
            {
                "source_text": "Xin chào",
                "reply_kind": "answer",
                "usage": {},
                "message_history": [],
                "issued_refs": {},
            },
        )
        assert queued is not None
        runs.append((owner, cid, UUID(queued.id)))

    class DropDone:
        async def append(self, run_id, event, data):
            if event == "done":
                raise ConnectionError("simulated terminal event loss")
            return await events.append(run_id, event, data)

    async def writer(source):
        yield source

    try:
        await asyncio.gather(
            process_run(store, events, runs[0][2], "worker-a", writer),
            process_run(store, cast(Any, DropDone()), runs[1][2], "worker-b", writer),
        )
        for owner, cid, run_id in runs:
            saved = store.get_turn(owner, cid, run_id)
            assert saved is not None and saved.status == "COMPLETED"
            assert saved.reply == "Xin chào"
        first_events = await events.read_after(runs[0][2], "0-0", block_ms=1)
        second_events = await events.read_after(runs[1][2], "0-0", block_ms=1)
        assert first_events[-1].event == "done"
        assert second_events[-1].event == "delta"
    finally:
        for _, _, run_id in runs:
            await redis.delete(events.key(run_id))
        await redis.aclose()
        engine.dispose()
