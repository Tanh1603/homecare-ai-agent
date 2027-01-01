"""Concurrency, chaos, fencing, sweeper, and cooperative cancellation tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from homecare_ai.cancellation import (
    CancellationToken,
    CooperativeCancellationMonitor,
)
from homecare_ai.conversation.repository import (
    Base,
    ClaimStatus,
    ConversationStore,
    QuotaExceededError,
    QuotaReservationRow,
    RunOutboxRow,
    TurnRow,
    UserQuotaRow,
)
from homecare_ai.conversation.schemas import TurnInput
from homecare_ai.metrics import METRICS
from homecare_ai.worker import process_run


def _make_store() -> tuple[ConversationStore, sessionmaker[Any]]:
    engine = create_engine(
        "sqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    return ConversationStore(sessions), sessions


def test_idempotency_quota_contention_and_midnight_rollover() -> None:
    store, sessions = _make_store()
    c1 = store.create("owner-1")
    c2 = store.create("owner-1")
    msg1 = uuid4()

    st1, t1 = store.enqueue_run(
        "owner-1",
        UUID(c1.id),
        TurnInput(message_id=msg1, expected_version=0, message="Chào bạn"),
        {"source_text": "Xin chào"},
        daily_token_limit=20_000,
        max_concurrent_runs=2,
        reserved_tokens_per_run=10_000,
    )
    assert st1 is ClaimStatus.CLAIMED and t1 is not None

    # Double-send with same message_id returns REPLAY and does NOT double-reserve quota
    st_rep, _ = store.enqueue_run(
        "owner-1",
        UUID(c1.id),
        TurnInput(message_id=msg1, expected_version=0, message="Chào bạn"),
        {"source_text": "Xin chào"},
        daily_token_limit=20_000,
        max_concurrent_runs=2,
        reserved_tokens_per_run=10_000,
    )
    assert st_rep is ClaimStatus.REPLAY
    with sessions() as s:
        q = s.get(UserQuotaRow, "owner-1")
        assert q is not None and q.active_runs == 1 and q.reserved_tokens == 10_000

    # Concurrent second run fills active_runs=2; third run hits QuotaExceededError with specific reason
    c3 = store.create("owner-1")
    st2, t2 = store.enqueue_run(
        "owner-1",
        UUID(c2.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Lượt 2"),
        {"source_text": "Ok 2"},
        daily_token_limit=30_000,
        max_concurrent_runs=2,
        reserved_tokens_per_run=10_000,
    )
    assert st2 is ClaimStatus.CLAIMED and t2 is not None
    with pytest.raises(QuotaExceededError, match="đồng thời"):
        store.enqueue_run(
            "owner-1",
            UUID(c3.id),
            TurnInput(message_id=uuid4(), expected_version=0, message="Lượt 3"),
            {"source_text": "Ok 3"},
            daily_token_limit=30_000,
            max_concurrent_runs=2,
            reserved_tokens_per_run=10_000,
        )

    # Midnight rollover: reservation from yesterday settles without adding to today's actual_tokens
    with sessions.begin() as s:
        res1 = s.scalar(
            select(QuotaReservationRow).where(QuotaReservationRow.run_id == t1.id)
        )
        assert res1 is not None
        res1.quota_date = "2020-01-01"
    claimed1 = store.claim_run(UUID(t1.id), "worker-1", lease_seconds=60)
    assert claimed1 is not None
    assert store.finish_run(
        UUID(t1.id),
        "worker-1",
        "Xin chào",
        prepared_override={
            "usage": {
                "input_tokens": 2000,
                "output_tokens": 500,
                "model": "gemini-3.5-flash-lite",
            }
        },
        lease_epoch=claimed1.lease_epoch,
    )
    with sessions() as s:
        q = s.get(UserQuotaRow, "owner-1")
        assert q is not None
        assert q.active_runs == 1
        assert q.actual_tokens == 0  # yesterday's reservation did not pollute today


def test_stale_worker_fencing_and_requeue_outbox_reset() -> None:
    METRICS.reset()
    store, sessions = _make_store()
    conv = store.create("owner-fence")
    _, queued = store.enqueue_run(
        "owner-fence",
        UUID(conv.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Kiểm tra"),
        {"source_text": "Kết quả"},
        daily_token_limit=50_000,
        max_concurrent_runs=2,
        reserved_tokens_per_run=10_000,
    )
    assert queued is not None

    # Mark outbox published, worker-old claims run (lease_epoch=2)
    with sessions.begin() as s:
        ob = s.scalar(select(RunOutboxRow).where(RunOutboxRow.run_id == queued.id))
        assert ob is not None
        ob.published = True
    w_old = store.claim_run(UUID(queued.id), "worker-old", lease_seconds=30)
    assert w_old is not None and w_old.lease_epoch == 2

    # Simulate worker-old crash -> lease expired before deadline -> Lease Recovery re-queues!
    with sessions.begin() as s:
        tr = s.get(TurnRow, queued.id)
        assert tr is not None
        tr.lease_until = datetime.now(UTC) - timedelta(seconds=5)
    stats = store.recover_stale_leases(allow_requeue=True)
    assert stats["requeued"] == 1

    # Outbox row was reset to published=False without UNIQUE(run_id) violation
    with sessions() as s:
        ob = s.scalar(select(RunOutboxRow).where(RunOutboxRow.run_id == queued.id))
        assert ob is not None and ob.published is False

    # worker-new claims run (lease_epoch=4 after requeue=3 + claim=4)
    w_new = store.claim_run(UUID(queued.id), "worker-new", lease_seconds=60)
    assert w_new is not None and w_new.lease_epoch > w_old.lease_epoch

    # Stale worker-old heartbeat & finish_run MUST be rejected!
    assert (
        store.heartbeat_run(
            UUID(queued.id), "worker-old", w_old.lease_epoch, lease_seconds=60
        )
        is False
    )
    assert (
        store.finish_run(
            UUID(queued.id),
            "worker-old",
            "Stale write",
            lease_epoch=w_old.lease_epoch,
        )
        is False
    )
    assert METRICS.counter("stale_write_rejections_total") >= 2

    # worker-new succeeds cleanly
    assert (
        store.finish_run(
            UUID(queued.id),
            "worker-new",
            "Kết quả",
            lease_epoch=w_new.lease_epoch,
        )
        is True
    )


def test_cancel_vs_deadline_precedence_and_reconciliation_sweeper_safety() -> None:
    store, sessions = _make_store()
    conv = store.create("owner-prec")
    _, queued = store.enqueue_run(
        "owner-prec",
        UUID(conv.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Test"),
        {"source_text": "Ok"},
        daily_token_limit=50_000,
        max_concurrent_runs=2,
        reserved_tokens_per_run=12_000,
    )
    assert queued is not None
    claimed = store.claim_run(UUID(queued.id), "worker-1", lease_seconds=60)
    assert claimed is not None

    # Quota Reconciliation Sweeper MUST skip non-terminal turns (deadlock safety)
    with sessions.begin() as s:
        res = s.scalar(
            select(QuotaReservationRow).where(QuotaReservationRow.run_id == queued.id)
        )
        assert res is not None
        res.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    rec1 = store.reconcile_expired_reservations()
    assert rec1["skipped_active"] == 1
    assert rec1["settled"] == 0

    # Cancel requested BEFORE deadline -> CANCELLED wins even when now >= deadline_at
    now = datetime.now(UTC)
    with sessions.begin() as s:
        tr = s.get(TurnRow, queued.id)
        assert tr is not None
        tr.deadline_at = now - timedelta(seconds=1)
        tr.cancel_requested = True
        tr.cancel_requested_at = now - timedelta(seconds=5)
    assert store.stop_run(
        UUID(queued.id),
        "worker-1",
        cancelled=True,
        timed_out=True,
        usage_status="UNKNOWN",
        lease_epoch=claimed.lease_epoch,
    )
    assert store.get_run_status(UUID(queued.id)) == "CANCELLED"

    # UNKNOWN usage settlement MUST NOT default to 0 (retains conservative reserved_amount=12000)
    with sessions() as s:
        res = s.scalar(
            select(QuotaReservationRow).where(QuotaReservationRow.run_id == queued.id)
        )
        assert res is not None
        assert res.status == "SETTLED"
        assert res.usage_status == "UNKNOWN"
        assert res.settled_amount == 12_000


class _BrokenRedis:
    """Simulates Redis Pub/Sub disconnect so DB polling fallback must cancel the run."""

    def pubsub(self) -> Any:
        raise ConnectionError("redis down")


class _FakeEvents:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def append(self, run_id: UUID, event: str, data: dict[str, Any]) -> str:
        self.events.append((event, data))
        return "1-0"


@pytest.mark.asyncio
async def test_cooperative_cancellation_survives_redis_disconnect_and_cancels_child_task() -> (
    None
):
    store, _ = _make_store()
    conv = store.create("owner-cancel")
    _, queued = store.enqueue_run(
        "owner-cancel",
        UUID(conv.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Run long"),
        {"source_text": "hello world"},
    )
    assert queued is not None
    claimed = store.claim_run(UUID(queued.id), "worker-c", lease_seconds=60)
    assert claimed is not None

    token = CancellationToken(
        run_id=UUID(queued.id),
        worker_id="worker-c",
        lease_epoch=claimed.lease_epoch,
        deadline_at=claimed.deadline_at,
    )
    monitor = CooperativeCancellationMonitor(
        store=store,
        token=token,
        redis=_BrokenRedis(),
        lease_seconds=60,
        poll_interval_seconds=0.05,
        heartbeat_interval_seconds=5.0,
    )
    await monitor.start()
    child_cancelled = False

    async def long_child() -> None:
        nonlocal child_cancelled
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            child_cancelled = True
            raise

    child = asyncio.create_task(long_child())
    token.register_task(child)
    try:
        # User cancels in DB while Redis is unavailable
        store.cancel_run("owner-cancel", UUID(conv.id), UUID(queued.id))
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(child, timeout=1.0)
        assert child_cancelled is True
        assert token.is_cancelled() is True
    finally:
        await monitor.stop()


@pytest.mark.asyncio
async def test_provider_disconnect_mid_stream_persists_failed_and_settles_quota() -> (
    None
):
    store, sessions = _make_store()
    conv = store.create("owner-stream")
    _, queued = store.enqueue_run(
        "owner-stream",
        UUID(conv.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Stream"),
        {"source_text": "abcdef"},
        daily_token_limit=50_000,
        max_concurrent_runs=2,
        reserved_tokens_per_run=5_000,
    )
    assert queued is not None
    events = _FakeEvents()

    async def failing_writer(text: str) -> AsyncIterator[str]:
        yield text[:2]
        raise ConnectionResetError("upstream stream disconnected")

    await process_run(
        store,
        events,  # type: ignore[arg-type]
        UUID(queued.id),
        "worker-s",
        failing_writer,
        lease_seconds=60,
    )
    assert store.get_run_status(UUID(queued.id)) == "FAILED"
    with sessions() as s:
        res = s.scalar(
            select(QuotaReservationRow).where(QuotaReservationRow.run_id == queued.id)
        )
        assert res is not None and res.status == "SETTLED"
        q = s.get(UserQuotaRow, "owner-stream")
        assert q is not None and q.active_runs == 0 and q.reserved_tokens == 0


def test_stop_run_timed_out_without_deadline_wins_over_cancel() -> None:
    store, sessions = _make_store()
    conv = store.create("owner-no-dl")
    _, queued = store.enqueue_run(
        "owner-no-dl",
        UUID(conv.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="No deadline"),
        {"source_text": "Ok"},
    )
    assert queued is not None
    claimed = store.claim_run(UUID(queued.id), "w1", lease_seconds=60)
    assert claimed is not None
    with sessions.begin() as s:
        row = s.get(TurnRow, queued.id)
        assert row is not None
        row.deadline_at = None
        row.cancel_requested = True
        row.cancel_requested_at = datetime.now(UTC)

    ok = store.stop_run(
        UUID(queued.id),
        "w1",
        cancelled=False,
        timed_out=True,
        lease_epoch=claimed.lease_epoch,
        enable_timed_out_status=True,
    )
    assert ok is True
    assert store.get_run_status(UUID(queued.id)) == "TIMED_OUT"


@pytest.mark.asyncio
async def test_cancellation_token_wait_respects_deadline() -> None:
    token = CancellationToken(
        run_id=uuid4(),
        worker_id="w1",
        lease_epoch=1,
        deadline_at=datetime.now(UTC) + timedelta(milliseconds=50),
    )
    reason = await asyncio.wait_for(token.wait(), timeout=1.0)
    assert reason == "deadline"
    assert token.is_cancelled() is True

    # Naive (timezone-free) deadline must also work without raising TypeError
    naive_dl = (datetime.now(UTC) + timedelta(milliseconds=50)).replace(tzinfo=None)
    naive_token = CancellationToken(
        run_id=uuid4(),
        worker_id="w1",
        lease_epoch=1,
        deadline_at=naive_dl,
    )
    assert await asyncio.wait_for(naive_token.wait(), timeout=1.0) == "deadline"


@pytest.mark.asyncio
async def test_poll_loop_survives_transient_db_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, _ = _make_store()
    conv = store.create("owner-poll")
    _, queued = store.enqueue_run(
        "owner-poll",
        UUID(conv.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Transient DB"),
        {"source_text": "Ok"},
    )
    assert queued is not None
    claimed = store.claim_run(UUID(queued.id), "w1", lease_seconds=60)
    assert claimed is not None
    token = CancellationToken(
        run_id=UUID(queued.id),
        worker_id="w1",
        lease_epoch=claimed.lease_epoch,
    )
    real_check = store.is_cancel_requested
    calls = {"n": 0}

    def flaky_check(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("transient db error")
        return real_check(*args, **kwargs)

    monkeypatch.setattr(store, "is_cancel_requested", flaky_check)
    monitor = CooperativeCancellationMonitor(
        store=store,
        token=token,
        redis=None,
        poll_interval_seconds=0.05,
        heartbeat_interval_seconds=10.0,
    )
    await monitor.start()
    try:
        await asyncio.sleep(0.12)
        store.cancel_run("owner-poll", UUID(conv.id), UUID(queued.id))
        reason = await asyncio.wait_for(token.wait(), timeout=1.0)
        assert reason == "cancelled"
        assert calls["n"] >= 3
    finally:
        await monitor.stop()


def test_mandatory_fencing_blocks_old_worker_after_reclaim_and_null_or_expired_lease() -> (
    None
):
    store, sessions = _make_store()
    conv = store.create("owner-fence-strict")
    _, queued = store.enqueue_run(
        "owner-fence-strict",
        UUID(conv.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Strict fencing"),
        {"source_text": "Ok"},
    )
    assert queued is not None
    run_id = UUID(queued.id)

    # Worker 1 claims epoch, then its lease expires and Worker 2 reclaims with a higher epoch.
    c1 = store.claim_run(run_id, "worker-old", lease_seconds=60)
    assert c1 is not None and c1.lease_epoch >= 1
    with sessions.begin() as s:
        row = s.get(TurnRow, queued.id)
        assert row is not None
        row.lease_until = datetime.now(UTC) - timedelta(seconds=5)
    store.recover_stale_leases(limit=10, allow_requeue=True)
    c2 = store.claim_run(run_id, "worker-new", lease_seconds=60)
    assert c2 is not None and c2.lease_epoch > c1.lease_epoch

    # Old worker MUST NOT write STREAMING, COMPLETED, or FAILED (even with new epoch or old epoch).
    assert (
        store.mark_streaming(run_id, "worker-old", lease_epoch=c1.lease_epoch) is False
    )
    assert (
        store.finish_run(run_id, "worker-old", "stale", lease_epoch=c1.lease_epoch)
        is False
    )
    assert (
        store.stop_run(
            run_id, "worker-old", lease_epoch=c1.lease_epoch, cancelled=False
        )
        is False
    )
    # Wrong epoch from worker-new is also rejected.
    assert store.mark_streaming(run_id, "worker-new", lease_epoch=0) is False
    assert (
        store.finish_run(run_id, "worker-new", "bad-epoch", lease_epoch=c1.lease_epoch)
        is False
    )
    assert store.stop_run(run_id, "worker-new", lease_epoch=c1.lease_epoch) is False

    # NULL lease_until MUST be rejected on all worker write transitions.
    with sessions.begin() as s:
        row = s.get(TurnRow, queued.id)
        assert row is not None
        row.lease_until = None
    assert (
        store.mark_streaming(run_id, "worker-new", lease_epoch=c2.lease_epoch) is False
    )
    assert (
        store.finish_run(run_id, "worker-new", "null-lease", lease_epoch=c2.lease_epoch)
        is False
    )
    assert store.stop_run(run_id, "worker-new", lease_epoch=c2.lease_epoch) is False

    # Expired lease_until MUST be rejected on all worker write transitions.
    with sessions.begin() as s:
        row = s.get(TurnRow, queued.id)
        assert row is not None
        row.lease_until = datetime.now(UTC) - timedelta(seconds=1)
    assert (
        store.mark_streaming(run_id, "worker-new", lease_epoch=c2.lease_epoch) is False
    )
    assert (
        store.finish_run(run_id, "worker-new", "exp-lease", lease_epoch=c2.lease_epoch)
        is False
    )
    assert store.stop_run(run_id, "worker-new", lease_epoch=c2.lease_epoch) is False

    # Restore valid lease -> worker-new succeeds cleanly with matching epoch.
    with sessions.begin() as s:
        row = s.get(TurnRow, queued.id)
        assert row is not None
        row.lease_until = datetime.now(UTC) + timedelta(seconds=60)
    assert (
        store.mark_streaming(run_id, "worker-new", lease_epoch=c2.lease_epoch) is True
    )
    assert (
        store.finish_run(run_id, "worker-new", "fresh", lease_epoch=c2.lease_epoch)
        is True
    )
    assert store.get_run_status(run_id) == "COMPLETED"


def test_retry_failed_turn_reuses_message_id_in_place_without_duplicates() -> None:
    store, sessions = _make_store()
    conv = store.create("owner-retry")
    cid = UUID(conv.id)
    mid = uuid4()
    turn_in = TurnInput(
        message_id=mid, expected_version=0, message="Máy lạnh chảy nước"
    )
    st, queued = store.enqueue_run(
        "owner-retry",
        cid,
        turn_in,
        {"source_text": "Ok"},
        daily_token_limit=300_000,
        max_concurrent_runs=2,
    )
    assert st is ClaimStatus.CLAIMED and queued is not None
    claimed = store.claim_run(UUID(queued.id), "w1", lease_seconds=60)
    assert claimed is not None
    assert (
        store.stop_run(
            UUID(queued.id),
            "w1",
            lease_epoch=claimed.lease_epoch,
            cancelled=False,
            error_reply="Tạm lỗi upstream",
        )
        is True
    )
    assert store.get_run_status(UUID(queued.id)) == "FAILED"

    # Standard replay without retry_failed keeps idempotency (returns existing FAILED turn).
    replay_st, replay_row = store.enqueue_run(
        "owner-retry", cid, turn_in, {"source_text": "Ok"}
    )
    assert replay_st is ClaimStatus.REPLAY and replay_row is not None
    assert replay_row.status == "FAILED"

    # Explicit retry_failed=True resets the exact same turn in-place (no duplicate row).
    retry_in = TurnInput(
        message_id=mid,
        expected_version=1,
        message="Máy lạnh chảy nước",
        retry_failed=True,
    )
    pf_st, _ = store.preflight(
        "owner-retry",
        cid,
        mid,
        1,
        "Máy lạnh chảy nước",
        retry_failed=True,
    )
    assert pf_st is ClaimStatus.CLAIMED
    retried_st, retried = store.enqueue_run(
        "owner-retry",
        cid,
        retry_in,
        {"source_text": "Ok retry"},
        daily_token_limit=300_000,
        max_concurrent_runs=2,
    )
    assert retried_st is ClaimStatus.CLAIMED and retried is not None
    assert retried.id == queued.id
    assert retried.status == "QUEUED"
    assert retried.reply is None
    assert retried.lease_epoch > claimed.lease_epoch

    _, turns, _, _ = store.list_turns("owner-retry", cid)
    assert len(turns) == 1 and turns[0].message_id == str(mid)

    # Outbox row must be unpublished again for re-delivery.
    with sessions() as s:
        outbox = s.scalar(select(RunOutboxRow).where(RunOutboxRow.run_id == queued.id))
        assert outbox is not None and outbox.published is False

    # Complete the retried turn and verify retry_failed=True NEVER overwrites a COMPLETED turn.
    c2 = store.claim_run(UUID(queued.id), "w2", lease_seconds=60)
    assert c2 is not None
    assert (
        store.finish_run(
            UUID(queued.id), "w2", "Đã xử lý xong", lease_epoch=c2.lease_epoch
        )
        is True
    )
    done_st, done_row = store.enqueue_run(
        "owner-retry", cid, retry_in, {"source_text": "Should not overwrite"}
    )
    assert done_st is ClaimStatus.REPLAY and done_row is not None
    assert done_row.status == "COMPLETED"
    assert done_row.reply == "Đã xử lý xong"
