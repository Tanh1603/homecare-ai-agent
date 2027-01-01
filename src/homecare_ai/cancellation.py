"""DB-backed cooperative cancellation, Redis Pub/Sub fast-path, and lease heartbeat.

Design invariants:
- PostgreSQL (ai_turns.cancel_requested / deadline_at / lease_epoch) is the source of truth.
- Redis Pub/Sub (`run:cancel:{run_id}`) is a latency optimization only.
- Race-free startup sequence:
  (1) Claim run in DB (bumping lease_epoch)
  (2) Subscribe to `run:cancel:{run_id}`
  (3) Re-read DB state immediately (trigger token if already cancelled/expired)
  (4) Execute with cancellation propagated to child asyncio.Tasks and controllable HTTP/LLM streams.
- On Redis disconnect: DB polling fallback stays active continuously; upon reconnect,
  re-subscribe and immediately re-read DB state.
- Billing caveat: closing client/HTTP streams does not guarantee immediate upstream LLM provider
  billing cutoff; terminal settlement records KNOWN or conservative ESTIMATED/UNKNOWN usage.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from homecare_ai.conversation.repository import ConversationStore

logger = logging.getLogger(__name__)


def cancel_channel(run_id: UUID) -> str:
    return f"run:cancel:{run_id}"


async def publish_cancel_signal(redis: Any | None, run_id: UUID) -> bool:
    """Best-effort Redis Pub/Sub wake-up after DB cancel commit (never fails caller)."""
    if redis is None:
        return False
    try:
        await redis.publish(cancel_channel(run_id), b"cancel")
        return True
    except Exception as exc:  # noqa: BLE001 - DB polling fallback guarantees delivery
        logger.warning(
            "Cancel pub/sub publish failed run_id=%s error_type=%s",
            run_id,
            type(exc).__name__,
        )
        return False


class RunCancelledError(Exception):
    """Raised cooperatively when a run is cancelled, hits deadline, or loses lease fencing."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class CancellationToken:
    """Cooperative cancellation handle propagated into ToolGateway and child asyncio tasks."""

    def __init__(
        self,
        *,
        run_id: UUID,
        worker_id: str,
        lease_epoch: int,
        deadline_at: datetime | None = None,
    ) -> None:
        self.run_id = run_id
        self.worker_id = worker_id
        self.lease_epoch = lease_epoch
        self.deadline_at = deadline_at
        self._event = asyncio.Event()
        self._reason: str | None = None
        self._child_tasks: set[asyncio.Task[Any]] = set()

    @property
    def reason(self) -> str | None:
        if self._reason is None and self.is_past_deadline():
            return "deadline"
        return self._reason

    def is_past_deadline(self, now: datetime | None = None) -> bool:
        if self.deadline_at is None:
            return False
        current = now if now is not None else datetime.now(UTC)
        target = (
            self.deadline_at.replace(tzinfo=UTC)
            if self.deadline_at.tzinfo is None
            else self.deadline_at.astimezone(UTC)
        )
        return current >= target

    def is_cancelled(self) -> bool:
        return self._event.is_set() or self.is_past_deadline()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise RunCancelledError(self._reason or "cancelled")
        if self.is_past_deadline():
            raise RunCancelledError("deadline")

    def trigger(self, reason: str = "cancelled") -> None:
        if not self._event.is_set():
            self._reason = reason
            self._event.set()
        for task in list(self._child_tasks):
            if not task.done():
                task.cancel()

    def register_task(self, task: asyncio.Task[Any]) -> None:
        self._child_tasks.add(task)
        task.add_done_callback(self._child_tasks.discard)
        if self.is_cancelled() and not task.done():
            task.cancel()

    async def wait(self) -> str:
        if self._event.is_set():
            return self._reason or "cancelled"
        if self.deadline_at is None:
            await self._event.wait()
            return self._reason or "cancelled"
        target = (
            self.deadline_at.replace(tzinfo=UTC)
            if self.deadline_at.tzinfo is None
            else self.deadline_at.astimezone(UTC)
        )
        remaining = (target - datetime.now(UTC)).total_seconds()
        if remaining <= 0:
            self.trigger("deadline")
            return self._reason or "deadline"
        try:
            await asyncio.wait_for(self._event.wait(), timeout=remaining)
        except TimeoutError:
            self.trigger("deadline")
        return self._reason or "cancelled"


class CooperativeCancellationMonitor:
    """Watches Redis Pub/Sub (with reconnect + DB re-read), DB poll fallback, and lease heartbeat."""

    def __init__(
        self,
        *,
        store: ConversationStore,
        token: CancellationToken,
        redis: Any | None = None,
        lease_seconds: int = 240,
        poll_interval_seconds: float = 0.5,
        heartbeat_interval_seconds: float = 15.0,
    ) -> None:
        self._store = store
        self._token = token
        self._redis = redis
        self._lease_seconds = max(1, lease_seconds)
        self._poll_interval = max(0.05, poll_interval_seconds)
        self._heartbeat_interval = max(0.2, heartbeat_interval_seconds)
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task[Any]] = []
        self._pubsub: Any | None = None

    async def start(self) -> None:
        """Race-free startup: subscribe first (if Redis up), then immediately re-read DB."""
        if self._redis is not None:
            await self._try_subscribe()
        # Mandatory step (3): re-read DB right after subscribe to close subscribe-race window.
        await self._check_db_once()
        if self._token.is_cancelled():
            return
        self._tasks.append(asyncio.create_task(self._poll_and_heartbeat_loop()))
        if self._redis is not None:
            self._tasks.append(asyncio.create_task(self._pubsub_loop()))

    async def stop(self) -> None:
        self._stop.set()
        for task in self._tasks:
            if not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        await self._close_pubsub()

    async def _try_subscribe(self) -> bool:
        if self._redis is None:
            return False
        try:
            pubsub = self._redis.pubsub()
            await pubsub.subscribe(cancel_channel(self._token.run_id))
            self._pubsub = pubsub
            return True
        except Exception as exc:  # noqa: BLE001 - fall back to DB polling
            logger.warning(
                "Cancel pub/sub subscribe unavailable run_id=%s error_type=%s",
                self._token.run_id,
                type(exc).__name__,
            )
            await self._close_pubsub()
            return False

    async def _close_pubsub(self) -> None:
        pubsub = self._pubsub
        self._pubsub = None
        if pubsub is None:
            return
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(cancel_channel(self._token.run_id))
        with contextlib.suppress(Exception):
            await pubsub.aclose()

    async def _check_db_once(self) -> None:
        if self._token.is_past_deadline():
            self._token.trigger("deadline")
            return
        cancelled = await asyncio.to_thread(
            self._store.is_cancel_requested,
            self._token.run_id,
            self._token.worker_id,
            lease_epoch=self._token.lease_epoch,
        )
        if cancelled:
            state = await asyncio.to_thread(
                self._store.inspect_run_state, self._token.run_id
            )
            if state is not None and (
                state.get("worker_id") != self._token.worker_id
                or state.get("lease_epoch") != self._token.lease_epoch
            ):
                self._token.trigger("fencing_lost")
            else:
                self._token.trigger("cancelled")

    async def _poll_and_heartbeat_loop(self) -> None:
        elapsed_since_hb = 0.0
        while not self._stop.is_set() and not self._token.is_cancelled():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self._poll_interval)
                return
            except TimeoutError:
                pass
            try:
                await self._check_db_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - keep polling on transient DB error
                logger.warning(
                    "Cancel DB poll failed run_id=%s error_type=%s",
                    self._token.run_id,
                    type(exc).__name__,
                )
            if self._token.is_cancelled():
                return
            elapsed_since_hb += self._poll_interval
            if elapsed_since_hb >= self._heartbeat_interval:
                elapsed_since_hb = 0.0
                try:
                    ok = await asyncio.to_thread(
                        self._store.heartbeat_run,
                        self._token.run_id,
                        self._token.worker_id,
                        self._token.lease_epoch,
                        self._lease_seconds,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - retry on next heartbeat
                    logger.warning(
                        "Lease heartbeat DB call failed run_id=%s error_type=%s",
                        self._token.run_id,
                        type(exc).__name__,
                    )
                    continue
                if not ok:
                    self._token.trigger("fencing_lost")
                    return

    async def _pubsub_loop(self) -> None:
        while not self._stop.is_set() and not self._token.is_cancelled():
            if self._pubsub is None:
                # Reconnect loop: subscribe again and immediately re-read DB state.
                await asyncio.sleep(min(1.0, self._poll_interval * 2))
                if self._stop.is_set() or self._token.is_cancelled():
                    return
                if await self._try_subscribe():
                    try:
                        await self._check_db_once()
                    except asyncio.CancelledError:
                        await self._close_pubsub()
                        raise
                    except Exception as exc:  # noqa: BLE001 - keep loop & close broken sub
                        logger.warning(
                            "Post-reconnect DB check failed run_id=%s error_type=%s",
                            self._token.run_id,
                            type(exc).__name__,
                        )
                        await self._close_pubsub()
                continue
            try:
                msg = await self._pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=0.5
                )
                if msg is not None:
                    await self._check_db_once()
                    if self._token.is_cancelled():
                        return
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - reconnect + DB polling stays active
                logger.warning(
                    "Cancel pub/sub disconnected run_id=%s error_type=%s",
                    self._token.run_id,
                    type(exc).__name__,
                )
                await self._close_pubsub()
