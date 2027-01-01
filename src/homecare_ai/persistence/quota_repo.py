"""Layer 5 Persistence Aggregate: User daily token quotas, reservations, and reconciliation sweeper.

Lock order invariant: ai_conversations -> ai_turns -> ai_quota_reservations -> ai_user_quotas.
The Reconciliation Sweeper NEVER calls Lease Recovery while holding ai_quota_reservations locks.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from homecare_ai.metrics import METRICS
from homecare_ai.persistence.models import (
    ACTIVE_RUN_STATUSES,
    RESERVED_TOKENS_PER_ACTIVE_RUN,
    TERMINAL_RUN_STATUSES,
    ConversationRow,
    QuotaReservationRow,
    TurnRow,
    UserQuotaRow,
    _as_utc,
    _vn_date_str,
    _vn_day_start_utc,
)


class QuotaRepo:
    """Repository for ai_user_quotas and ai_quota_reservations."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def check_user_quota(
        self,
        owner_id: str,
        *,
        daily_token_limit: int,
        max_concurrent_runs: int,
        reserved_tokens_per_run: int = RESERVED_TOKENS_PER_ACTIVE_RUN,
    ) -> tuple[bool, str | None]:
        """Enforce per-user concurrent active runs and daily token budget."""
        with self._sessions() as session:
            return _evaluate_user_quota(
                session,
                owner_id,
                daily_token_limit=daily_token_limit,
                max_concurrent_runs=max_concurrent_runs,
                reserved_tokens_per_run=reserved_tokens_per_run,
            )

    def reconcile_expired_reservations(self, limit: int = 25) -> dict[str, int]:
        """Multi-instance Quota Reconciliation Sweeper (NEVER invokes Lease Recovery under reservation lock)."""
        now = datetime.now(UTC)
        stats = {"settled": 0, "skipped_active": 0, "errors": 0}
        with self._sessions() as probe:
            backlog = probe.scalars(
                select(QuotaReservationRow.created_at).where(
                    QuotaReservationRow.status == "RESERVED",
                    QuotaReservationRow.expires_at <= now,
                )
            ).all()
            METRICS.set_gauge("quota_reconciliation_backlog", float(len(backlog)))
            if backlog:
                oldest = min(
                    (_as_utc(ts) or now for ts in backlog),
                    default=now,
                )
                METRICS.set_gauge(
                    "quota_reservation_max_age_seconds",
                    max(0.0, (now - oldest).total_seconds()),
                )
            else:
                METRICS.set_gauge("quota_reservation_max_age_seconds", 0.0)
            res_ids = list(
                probe.scalars(
                    select(QuotaReservationRow.id)
                    .where(
                        QuotaReservationRow.status == "RESERVED",
                        QuotaReservationRow.expires_at <= now,
                    )
                    .order_by(QuotaReservationRow.expires_at)
                    .limit(limit)
                ).all()
            )

        for res_id in res_ids:
            try:
                with self._sessions.begin() as session:
                    is_pg = (
                        session.get_bind() is not None
                        and session.get_bind().dialect.name == "postgresql"
                    )
                    res_q = select(QuotaReservationRow).where(
                        QuotaReservationRow.id == res_id,
                        QuotaReservationRow.status == "RESERVED",
                        QuotaReservationRow.expires_at <= now,
                    )
                    if is_pg:
                        res_q = res_q.with_for_update(skip_locked=True)
                    reservation = session.scalar(res_q)
                    if reservation is None:
                        continue
                    turn = session.get(TurnRow, reservation.run_id)
                    if turn is not None and turn.status not in TERMINAL_RUN_STATUSES:
                        # Deadlock safety: skip non-terminal turns so Lease Recovery handles them independently.
                        stats["skipped_active"] += 1
                        continue
                    turn_usage = (
                        turn.usage
                        if turn is not None and isinstance(turn.usage, dict)
                        else {}
                    )
                    raw_u_status = turn_usage.get("usage_status")
                    if isinstance(raw_u_status, str) and raw_u_status in {
                        "KNOWN",
                        "ESTIMATED",
                        "UNKNOWN",
                    }:
                        u_status = raw_u_status
                    elif turn is not None and turn.started_at is None:
                        u_status = "KNOWN"
                    else:
                        u_status = "UNKNOWN"
                    _settle_locked_reservation(
                        session,
                        reservation=reservation,
                        usage=turn_usage,
                        usage_status=u_status,
                        released=(turn is not None and turn.started_at is None),
                        now=now,
                    )
                    stats["settled"] += 1
            except Exception:  # noqa: BLE001 - isolate single reservation failure
                stats["errors"] += 1
                METRICS.inc("reconciliation_failures_total")
        return stats


def _lock_or_create_user_quota(
    session: Session, owner_id: str, today_vn: str, now: datetime
) -> UserQuotaRow:
    """Lock owner's UserQuotaRow FOR UPDATE (creating on first use) and roll over day cleanly."""
    is_pg = (
        session.get_bind() is not None
        and session.get_bind().dialect.name == "postgresql"
    )
    q = select(UserQuotaRow).where(UserQuotaRow.owner_id == owner_id)
    if is_pg:
        q = q.with_for_update()
    row = session.scalar(q)
    if row is None:
        if is_pg:
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            session.execute(
                pg_insert(UserQuotaRow)
                .values(
                    owner_id=owner_id,
                    quota_date=today_vn,
                    active_runs=0,
                    reserved_tokens=0,
                    actual_tokens=0,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=["owner_id"])
            )
            row = session.scalar(q)
            assert row is not None
        else:
            row = UserQuotaRow(
                owner_id=owner_id,
                quota_date=today_vn,
                active_runs=0,
                reserved_tokens=0,
                actual_tokens=0,
                updated_at=now,
            )
            session.add(row)
            session.flush()
    if row.quota_date != today_vn:
        row.quota_date = today_vn
        row.actual_tokens = 0
        row.updated_at = now
    return row


def _settle_quota_reservation(
    session: Session,
    *,
    run_id: str,
    owner_id: str,
    usage: dict[str, Any],
    usage_status: str,
    released: bool,
    now: datetime,
    locked_quota_row: UserQuotaRow | None = None,
) -> bool:
    """Idempotent reservation settlement in canonical lock order (reservation -> user_quota)."""
    is_pg = (
        session.get_bind() is not None
        and session.get_bind().dialect.name == "postgresql"
    )
    res_q = select(QuotaReservationRow).where(
        QuotaReservationRow.run_id == run_id,
        QuotaReservationRow.status == "RESERVED",
    )
    if is_pg:
        res_q = res_q.with_for_update()
    reservation = session.scalar(res_q)
    if reservation is None:
        return False
    _settle_locked_reservation(
        session,
        reservation=reservation,
        usage=usage,
        usage_status=usage_status,
        released=released,
        now=now,
        locked_quota_row=locked_quota_row,
    )
    return True


def _settle_locked_reservation(
    session: Session,
    *,
    reservation: QuotaReservationRow,
    usage: dict[str, Any],
    usage_status: str,
    released: bool,
    now: datetime,
    locked_quota_row: UserQuotaRow | None = None,
) -> None:
    today_vn = _vn_date_str(now)
    quota_row = locked_quota_row or _lock_or_create_user_quota(
        session, reservation.owner_id, today_vn, now
    )
    recorded_tokens = _int_metric(usage.get("input_tokens")) + _int_metric(
        usage.get("output_tokens")
    )
    if released:
        settled_amount = 0
        final_res_status = "RELEASED"
    elif usage_status == "KNOWN":
        settled_amount = recorded_tokens
        final_res_status = "SETTLED"
    elif usage_status == "ESTIMATED":
        # Conservative estimate when interrupted mid-flight.
        settled_amount = max(
            recorded_tokens,
            min(reservation.reserved_amount, max(1000, recorded_tokens)),
        )
        final_res_status = "SETTLED"
    else:
        # UNKNOWN (e.g. worker died mid-LLM with no recorded usage): never default to 0.
        settled_amount = max(recorded_tokens, reservation.reserved_amount)
        final_res_status = "SETTLED"

    reservation.status = final_res_status
    reservation.usage_status = usage_status
    reservation.settled_amount = settled_amount
    reservation.reconciled_at = now

    quota_row.active_runs = max(0, (quota_row.active_runs or 0) - 1)
    quota_row.reserved_tokens = max(
        0, (quota_row.reserved_tokens or 0) - reservation.reserved_amount
    )
    # Midnight rollover check using reservation.quota_date: only add to today's actual_tokens if same VN date.
    if reservation.quota_date == quota_row.quota_date:
        quota_row.actual_tokens = (quota_row.actual_tokens or 0) + settled_amount
    quota_row.updated_at = now


def _evaluate_user_quota(
    session: Session,
    owner_id: str,
    *,
    daily_token_limit: int,
    max_concurrent_runs: int,
    reserved_tokens_per_run: int = RESERVED_TOKENS_PER_ACTIVE_RUN,
    now: datetime | None = None,
    quota_row: UserQuotaRow | None = None,
) -> tuple[bool, str | None]:
    """Evaluate per-user concurrent active runs and daily token budget in Vietnam TZ."""
    current = now if now is not None else datetime.now(UTC)
    today_vn = _vn_date_str(current)
    day_start = _vn_day_start_utc(current)
    rows = session.execute(
        select(
            TurnRow.status,
            TurnRow.usage,
            TurnRow.created_at,
            TurnRow.lease_until,
            ConversationRow.busy_until,
        )
        .join(ConversationRow, TurnRow.conversation_id == ConversationRow.id)
        .where(
            ConversationRow.owner_id == owner_id,
            or_(
                TurnRow.created_at >= day_start,
                TurnRow.status.in_(tuple(ACTIVE_RUN_STATUSES)),
            ),
        )
    ).all()
    effective_reserve = max(0, min(reserved_tokens_per_run, daily_token_limit))
    active_count = 0
    daily_tokens = 0
    for row_status, row_usage, created_at, lease_until, busy_until in rows:
        created_utc = _as_utc(created_at)
        is_today = created_utc is not None and created_utc >= day_start
        turn_tokens = 0
        if is_today and isinstance(row_usage, dict):
            turn_tokens = _int_metric(row_usage.get("input_tokens")) + _int_metric(
                row_usage.get("output_tokens")
            )
        lease_exp = _as_utc(lease_until)
        busy_exp = _as_utc(busy_until)
        is_stale = (lease_exp is not None and lease_exp <= current) or (
            busy_exp is not None and busy_exp <= current
        )
        if row_status in ACTIVE_RUN_STATUSES and not is_stale:
            active_count += 1
            # Reserve budget for non-expired in-flight runs so concurrent calls cannot burst past cap.
            daily_tokens += (
                max(turn_tokens, effective_reserve) if is_today else effective_reserve
            )
        elif is_today:
            daily_tokens += turn_tokens

    # Combine with locked ai_user_quotas ledger when present (handles both ledger rows and legacy test rows).
    q_row = quota_row
    if q_row is None:
        q_row = session.get(UserQuotaRow, owner_id)
    if q_row is not None:
        ledger_active = q_row.active_runs or 0
        ledger_tokens = (q_row.reserved_tokens or 0) + (
            (q_row.actual_tokens or 0) if q_row.quota_date == today_vn else 0
        )
        active_count = max(active_count, ledger_active)
        daily_tokens = max(daily_tokens, ledger_tokens)

    if active_count >= max_concurrent_runs:
        return (
            False,
            f"Bạn đang có {active_count} lượt xử lý chạy đồng thời. Vui lòng đợi hoàn tất rồi gửi tiếp.",
        )
    if daily_tokens >= daily_token_limit:
        return (
            False,
            "Bạn đã đạt hạn mức sử dụng trợ lý AI trong ngày. Vui lòng quay lại vào ngày mai.",
        )
    return True, None


def _int_metric(value: object) -> int:
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool) and value > 0
        else 0
    )
