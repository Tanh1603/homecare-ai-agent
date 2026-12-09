"""Redis Stream transport for resumable, ordered run events."""

import json
import re
from dataclasses import dataclass
from typing import Any, cast
from uuid import UUID

from redis.asyncio import Redis

_CURSOR = re.compile(r"^[0-9]{1,20}-[0-9]{1,20}$")
_EVENTS = {"status", "delta", "done", "error", "cancelled"}
_TERMINAL = {"done", "error", "cancelled"}


def valid_cursor(value: str | None) -> str:
    if value is None or value == "":
        return "0-0"
    if not _CURSOR.fullmatch(value):
        raise ValueError("invalid Last-Event-ID")
    return value


@dataclass(frozen=True)
class RunEvent:
    id: str
    event: str
    data: dict[str, Any]


class RunEventStream:
    def __init__(self, redis: Redis, *, terminal_ttl_seconds: int = 86400) -> None:
        self._redis = redis
        self._ttl = terminal_ttl_seconds

    @staticmethod
    def key(run_id: UUID) -> str:
        return f"ai:run:{run_id}:events"

    async def ping(self) -> bool:
        return bool(await self._redis.ping())

    async def append(self, run_id: UUID, event: str, data: dict[str, Any]) -> str:
        if event not in _EVENTS:
            raise ValueError("invalid run event")
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > 16384:
            raise ValueError("run event exceeds size limit")
        key = self.key(run_id)
        event_id = await self._redis.xadd(key, {"event": event, "data": encoded})
        if event in _TERMINAL:
            await self._redis.expire(key, self._ttl)
        return event_id.decode() if isinstance(event_id, bytes) else event_id

    async def read_after(
        self, run_id: UUID, cursor: str | None, *, block_ms: int = 10000
    ) -> list[RunEvent]:
        key = self.key(run_id)
        rows = cast(
            Any,
            await self._redis.xread(
                {key: valid_cursor(cursor)},
                count=100,
                block=max(1, min(block_ms, 15000)),
            ),
        )
        events: list[RunEvent] = []
        for _, entries in rows:
            for event_id, raw in entries:
                kind = raw[b"event"] if b"event" in raw else raw["event"]
                body = raw[b"data"] if b"data" in raw else raw["data"]
                events.append(
                    RunEvent(
                        event_id.decode() if isinstance(event_id, bytes) else event_id,
                        kind.decode() if isinstance(kind, bytes) else kind,
                        json.loads(body),
                    )
                )
        return events
