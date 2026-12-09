from typing import Any, cast

import pytest
from pamqp.commands import Basic

from homecare_ai.queue import publish_pending_runs


class FakeRow:
    id = "31bfc8ac-2450-4219-a940-95fa2e5fbfb2"
    run_id = "b3d75cd5-b70a-467d-8785-9fd2602e7871"


class FakeStore:
    def __init__(self):
        self.marked = []

    def pending_publications(self, limit):
        assert limit == 25
        return [FakeRow()]

    def mark_published(self, outbox_id):
        self.marked.append(outbox_id)
        return True


class FakeExchange:
    def __init__(self, confirmation=True):
        self.confirmation = confirmation
        self.messages = []

    async def publish(self, message, *, routing_key, timeout):
        self.messages.append((message, routing_key))
        return self.confirmation


@pytest.mark.asyncio
async def test_outbox_marked_only_after_broker_confirmation() -> None:
    store = FakeStore()
    failed = FakeExchange(confirmation=False)
    assert await publish_pending_runs(cast(Any, store), cast(Any, failed)) == 0
    assert store.marked == []
    assert (
        await publish_pending_runs(
            cast(Any, store),
            cast(Any, FakeExchange(confirmation=cast(Any, Basic.Nack()))),
        )
        == 0
    )
    assert store.marked == []
    confirmed = FakeExchange()
    assert await publish_pending_runs(cast(Any, store), cast(Any, confirmed)) == 1
    assert len(store.marked) == 1
    assert confirmed.messages[0][0].body.decode() == FakeRow.run_id
    assert confirmed.messages[0][1] == "ai.runs"
