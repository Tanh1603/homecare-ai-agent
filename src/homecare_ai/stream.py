"""Redis Stream transport for resumable, ordered run events."""

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, cast
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from redis.asyncio import Redis
from redis.exceptions import TimeoutError as RedisTimeoutError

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
        try:
            rows = cast(
                Any,
                await self._redis.xread(
                    {key: valid_cursor(cursor)},
                    count=100,
                    block=max(1, min(block_ms, 15000)),
                ),
            )
        except RedisTimeoutError:
            return []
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


@dataclass(frozen=True)
class RunHandoff:
    """Ephemeral, single-use execution credentials & optional image references passed via Redis."""

    access_token: str
    image_content: tuple[bytes, str] | None = None
    attachment_media_ids: tuple[str, ...] = ()
    actor_email: str | None = None
    actor_phone: str | None = None


class RunHandoffStore:
    """Encrypted, short-lived, single-use Redis handoff so JWTs and images never enter RabbitMQ or PostgreSQL."""

    def __init__(self, redis: Redis, secret: str, *, ttl_seconds: int = 180) -> None:
        if not secret or not secret.strip():
            raise ValueError("handoff encryption secret is required")
        key = base64.urlsafe_b64encode(
            hashlib.sha256(f"{secret.strip()}:ai-run-handoff".encode()).digest()
        )
        self._redis = redis
        self._fernet = Fernet(key)
        self._ttl = max(30, ttl_seconds)

    @staticmethod
    def key(run_id: UUID) -> str:
        return f"ai:run:{run_id}:handoff"

    async def put(self, run_id: UUID, handoff: RunHandoff) -> None:
        payload: dict[str, Any] = {"t": handoff.access_token}
        if handoff.attachment_media_ids:
            payload["am"] = list(handoff.attachment_media_ids)
        elif handoff.image_content is not None:
            raw, mime = handoff.image_content
            payload["ib"] = base64.b64encode(raw).decode("ascii")
            payload["im"] = mime
        if handoff.actor_email:
            payload["ae"] = handoff.actor_email
        if handoff.actor_phone:
            payload["ap"] = handoff.actor_phone
        token = self._fernet.encrypt(
            json.dumps(payload, separators=(",", ":")).encode("utf-8")
        )
        await self._redis.set(self.key(run_id), token, ex=self._ttl)

    async def pop(self, run_id: UUID) -> RunHandoff | None:
        raw_token = await cast(Any, self._redis).getdel(self.key(run_id))
        if raw_token is None:
            return None
        try:
            data = json.loads(
                self._fernet.decrypt(raw_token, ttl=self._ttl).decode("utf-8")
            )
        except (InvalidToken, ValueError, KeyError):
            return None
        access_token = data.get("t")
        if not isinstance(access_token, str) or not access_token:
            return None
        image_content: tuple[bytes, str] | None = None
        if isinstance(data.get("ib"), str) and isinstance(data.get("im"), str):
            image_content = (base64.b64decode(data["ib"]), data["im"])
        raw_ids = data.get("am")
        attachment_media_ids = (
            tuple(m for m in raw_ids if isinstance(m, str) and m.strip())
            if isinstance(raw_ids, list)
            else ()
        )
        raw_ae = data.get("ae")
        raw_ap = data.get("ap")
        return RunHandoff(
            access_token=access_token,
            image_content=image_content,
            attachment_media_ids=attachment_media_ids,
            actor_email=raw_ae if isinstance(raw_ae, str) and raw_ae else None,
            actor_phone=raw_ap if isinstance(raw_ap, str) and raw_ap else None,
        )

    async def delete(self, run_id: UUID) -> None:
        await self._redis.delete(self.key(run_id))
