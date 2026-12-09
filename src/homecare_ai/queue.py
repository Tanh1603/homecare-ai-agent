"""Durable RabbitMQ run dispatch backed by the PostgreSQL outbox."""

import asyncio
from uuid import UUID

import aio_pika
from pamqp.commands import Basic

from homecare_ai.conversation.repository import ConversationStore

QUEUE_NAME = "ai.runs"
DEAD_QUEUE_NAME = "ai.runs.dead"
DEAD_EXCHANGE_NAME = "ai.runs.dlx"


async def declare_run_queue(
    channel: aio_pika.abc.AbstractChannel,
) -> aio_pika.abc.AbstractQueue:
    dead_exchange = await channel.declare_exchange(
        DEAD_EXCHANGE_NAME, aio_pika.ExchangeType.DIRECT, durable=True
    )
    dead_queue = await channel.declare_queue(DEAD_QUEUE_NAME, durable=True)
    await dead_queue.bind(dead_exchange, routing_key=DEAD_QUEUE_NAME)
    return await channel.declare_queue(
        QUEUE_NAME,
        durable=True,
        arguments={
            "x-dead-letter-exchange": DEAD_EXCHANGE_NAME,
            "x-dead-letter-routing-key": DEAD_QUEUE_NAME,
        },
    )


async def publish_pending_runs(
    store: ConversationStore,
    exchange: aio_pika.abc.AbstractExchange,
    *,
    limit: int = 25,
) -> int:
    rows = await asyncio.to_thread(store.pending_publications, limit)
    published = 0
    for row in rows:
        message = aio_pika.Message(
            body=row.run_id.encode("ascii"),
            content_type="text/plain",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=row.run_id,
        )
        confirmed = await exchange.publish(message, routing_key=QUEUE_NAME, timeout=10)
        if confirmed is not True and not isinstance(confirmed, Basic.Ack):
            break
        if await asyncio.to_thread(store.mark_published, UUID(row.id)):
            published += 1
    return published
