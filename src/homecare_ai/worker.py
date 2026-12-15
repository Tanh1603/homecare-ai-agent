"""Background AI generation; the HTTP/SSE client never runs a model."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from uuid import UUID, uuid4

import aio_pika
from redis.asyncio import Redis

from homecare_ai.agents.model import create_model
from homecare_ai.agents.streaming_reply import stream_verified_reply
from homecare_ai.config import Settings, get_settings
from homecare_ai.conversation.repository import ConversationStore
from homecare_ai.database import create_session_factory
from homecare_ai.queue import declare_run_queue, publish_pending_runs
from homecare_ai.stream import RunEventStream

logger = logging.getLogger(__name__)
ReplyWriter = Callable[[str], AsyncIterator[str]]


async def process_run(
    store: ConversationStore,
    events: RunEventStream,
    run_id: UUID,
    worker_id: str,
    writer: ReplyWriter,
    *,
    lease_seconds: int = 240,
) -> None:
    row = await asyncio.to_thread(store.claim_run, run_id, worker_id, lease_seconds)
    if row is None:
        return  # Duplicate delivery, cancelled run, or prior worker ownership.
    prepared = row.prepared_context or {}
    source = prepared.get("source_text")
    if not isinstance(source, str) or not source or len(source) > 12000:
        await asyncio.to_thread(store.stop_run, run_id, worker_id, cancelled=False)
        await events.append(run_id, "error", {"status": "FAILED"})
        return
    accumulated = ""
    try:
        await events.append(run_id, "status", {"status": "RUNNING"})
        async for delta in writer(source):
            if await asyncio.to_thread(store.is_cancel_requested, run_id, worker_id):
                await asyncio.to_thread(
                    store.stop_run, run_id, worker_id, cancelled=True
                )
                await events.append(run_id, "cancelled", {"status": "CANCELLED"})
                return
            if not isinstance(delta, str) or not source.startswith(accumulated + delta):
                raise ValueError("model text differs from verified source")
            if delta:
                if not accumulated and not await asyncio.to_thread(
                    store.mark_streaming, run_id, worker_id
                ):
                    await asyncio.to_thread(
                        store.stop_run, run_id, worker_id, cancelled=True
                    )
                    await events.append(run_id, "cancelled", {"status": "CANCELLED"})
                    return
                await events.append(run_id, "delta", {"text": delta})
                accumulated += delta
        if accumulated != source:
            raise ValueError("incomplete model output")
        if await asyncio.to_thread(store.finish_run, run_id, worker_id, accumulated):
            done_payload: dict[str, object] = {
                "status": "COMPLETED",
                "run_id": str(run_id),
                "version": row.version,
                "reply_kind": prepared.get("reply_kind"),
                "requested_fields": prepared.get("requested_fields", []),
            }
            ui_blocks = prepared.get("ui_blocks")
            if isinstance(ui_blocks, list) and ui_blocks:
                done_payload["ui_blocks"] = ui_blocks
            await events.append(run_id, "done", done_payload)
        else:
            await asyncio.to_thread(store.stop_run, run_id, worker_id, cancelled=True)
            await events.append(run_id, "cancelled", {"status": "CANCELLED"})
    except asyncio.CancelledError:
        await asyncio.shield(
            asyncio.to_thread(store.stop_run, run_id, worker_id, cancelled=False)
        )
        raise
    except Exception as exc:  # noqa: BLE001 - persist terminal failure before ack
        logger.warning(
            "AI run failed run_id=%s error_type=%s", run_id, type(exc).__name__
        )
        stopped = await asyncio.to_thread(
            store.stop_run, run_id, worker_id, cancelled=False
        )
        if stopped:
            try:
                await events.append(run_id, "error", {"status": "FAILED"})
            except Exception as terminal_exc:  # noqa: BLE001 - GET reconciles PostgreSQL
                logger.warning(
                    "Terminal run event unavailable run_id=%s error_type=%s",
                    run_id,
                    type(terminal_exc).__name__,
                )


async def _publish_loop(
    store: ConversationStore, channel: aio_pika.abc.AbstractChannel
) -> None:
    while True:
        try:
            await publish_pending_runs(store, channel.default_exchange)
            await asyncio.to_thread(store.expire_stale_runs)
        except Exception as exc:  # noqa: BLE001 - retry outbox publication
            logger.warning(
                "Run outbox publication failed error_type=%s", type(exc).__name__
            )
        await asyncio.sleep(1)


async def run_worker(settings: Settings) -> None:
    engine, sessions = create_session_factory(settings)
    store = ConversationStore(sessions)
    redis = Redis.from_url(settings.ai_redis_url, decode_responses=False)
    events = RunEventStream(redis)
    rabbit = await aio_pika.connect_robust(settings.ai_rabbitmq_url)
    channel = await rabbit.channel(publisher_confirms=True)
    await channel.set_qos(prefetch_count=1)
    queue = await declare_run_queue(channel)
    model = create_model(settings)
    worker_id = str(uuid4())

    async def writer(source: str) -> AsyncIterator[str]:
        async for delta in stream_verified_reply(settings, model, source):
            yield delta

    publisher = asyncio.create_task(_publish_loop(store, channel))
    try:
        async with queue.iterator() as messages:
            async for message in messages:
                async with message.process(requeue=False):
                    try:
                        run_id = UUID(message.body.decode("ascii"))
                    except (ValueError, UnicodeDecodeError):
                        logger.warning("Invalid run job discarded")
                        continue
                    await process_run(
                        store,
                        events,
                        run_id,
                        worker_id,
                        writer,
                        lease_seconds=int(settings.llm_timeout_seconds) + 60,
                    )
    finally:
        publisher.cancel()
        await asyncio.gather(publisher, return_exceptions=True)
        await rabbit.close()
        await redis.aclose()
        engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker(get_settings()))


if __name__ == "__main__":
    main()
