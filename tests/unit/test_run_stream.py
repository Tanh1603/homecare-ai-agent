import json
from typing import Any, cast
from uuid import uuid4

import pytest

from homecare_ai.stream import RunEventStream, valid_cursor


class FakeRedis:
    def __init__(self):
        self.rows = []
        self.expirations = []

    async def xadd(self, key, fields):
        event_id = f"1000-{len(self.rows)}"
        self.rows.append((key, event_id, fields))
        return event_id.encode()

    async def xread(self, streams, *, count, block):
        key, cursor = next(iter(streams.items()))
        rows = [
            (eid.encode(), fields)
            for row_key, eid, fields in self.rows
            if row_key == key and eid > cursor
        ]
        return [(key.encode(), rows[:count])] if rows else []

    async def expire(self, key, seconds):
        self.expirations.append((key, seconds))


def test_cursor_rejects_unbounded_or_invalid_values() -> None:
    assert valid_cursor(None) == "0-0"
    assert valid_cursor("123-4") == "123-4"
    with pytest.raises(ValueError):
        valid_cursor("../../other-run")


@pytest.mark.asyncio
async def test_redis_stream_order_replay_and_terminal_ttl() -> None:
    redis = FakeRedis()
    stream = RunEventStream(cast(Any, redis), terminal_ttl_seconds=3600)
    run_id = uuid4()
    first = await stream.append(run_id, "status", {"status": "RUNNING"})
    second = await stream.append(run_id, "delta", {"text": "Xin "})
    await stream.append(run_id, "done", {"reply": "Xin chào"})
    replay = await stream.read_after(run_id, first, block_ms=1)
    assert [event.event for event in replay] == ["delta", "done"]
    assert replay[0].id == second
    assert json.loads(redis.rows[1][2]["data"])["text"] == "Xin "
    assert redis.expirations == [(f"ai:run:{run_id}:events", 3600)]
