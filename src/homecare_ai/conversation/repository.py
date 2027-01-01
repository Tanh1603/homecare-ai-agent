"""Owner-scoped, optimistic conversation storage for a supplied SQLAlchemy session factory."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    delete,
    exists,
    or_,
    select,
    update,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from homecare_ai.conversation.schemas import StudyTelemetryEventInput, TurnInput
from homecare_ai.metrics import METRICS, estimate_cost_usd

DEFAULT_TURN_LEASE_SECONDS = 330
RESERVED_TOKENS_PER_ACTIVE_RUN = 15_000
TERMINAL_RUN_STATUSES = frozenset({"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"})
ACTIVE_RUN_STATUSES = frozenset({"QUEUED", "RUNNING", "STREAMING"})
_VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def _vn_day_start_utc(now: datetime | None = None) -> datetime:
    current = now if now is not None else datetime.now(UTC)
    local_midnight = current.astimezone(_VIETNAM_TZ).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return local_midnight.astimezone(UTC)


def _vn_date_str(now: datetime | None = None) -> str:
    current = now if now is not None else datetime.now(UTC)
    return current.astimezone(_VIETNAM_TZ).date().isoformat()


MAX_REPLY_CHARS = 12000


def bound_reply(text: str, limit: int = MAX_REPLY_CHARS) -> str:
    if len(text) <= limit:
        return text
    cutoff = limit - 1
    split_at = max(text.rfind("\n", 0, cutoff), text.rfind(" ", 0, cutoff))
    if split_at >= limit // 2:
        return text[:split_at].rstrip() + "…"
    return text[:cutoff] + "…"


def turn_fingerprint(
    prompt: str,
    address_id: UUID | None = None,
    *,
    turn_type: str = "text",
    selection_kind: str | None = None,
    selected_ref: str | None = None,
    control_action: str | None = None,
    image_sha256: str | None = None,
    image_mime_type: str | None = None,
) -> str:
    payload: dict[str, Any] = {
        "prompt": prompt,
        "address_id": str(address_id) if address_id is not None else None,
        "turn_type": turn_type,
        "selection_kind": selection_kind,
        "selected_ref": selected_ref,
        "control_action": control_action,
    }
    if image_sha256 is not None:
        payload["image_sha256"] = image_sha256
        payload["image_mime_type"] = image_mime_type
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    pass


class ConversationRow(Base):
    __tablename__ = "ai_conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(200), index=True)
    title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    condition: Mapped[str | None] = mapped_column(String(1), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=0)
    busy: Mapped[bool] = mapped_column(Boolean, default=False)
    busy_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    active_task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    issued_refs: Mapped[dict[str, dict[str, str]] | None] = mapped_column(
        JSON, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TurnRow(Base):
    __tablename__ = "ai_turns"
    __table_args__ = (
        UniqueConstraint("conversation_id", "message_id"),
        UniqueConstraint("conversation_id", "version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("ai_conversations.id", ondelete="CASCADE"), index=True
    )
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    message_id: Mapped[str] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer)
    prompt: Mapped[str] = mapped_column(String(4000))
    attachments: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, nullable=True
    )
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reply: Mapped[str | None] = mapped_column(String(12000), nullable=True)
    reply_meta: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    usage: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    message_history: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, nullable=True
    )
    status: Mapped[str] = mapped_column(String(16))
    prepared_context: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    lease_epoch: Mapped[int] = mapped_column(Integer, default=0)
    deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UserQuotaRow(Base):
    __tablename__ = "ai_user_quotas"

    owner_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    quota_date: Mapped[str] = mapped_column(String(10))
    active_runs: Mapped[int] = mapped_column(Integer, default=0)
    reserved_tokens: Mapped[int] = mapped_column(Integer, default=0)
    actual_tokens: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class QuotaReservationRow(Base):
    __tablename__ = "ai_quota_reservations"
    __table_args__ = (
        Index("ix_ai_quota_reservations_status_expires", "status", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("ai_turns.id", ondelete="CASCADE"), unique=True
    )
    owner_id: Mapped[str] = mapped_column(String(200), index=True)
    quota_date: Mapped[str] = mapped_column(String(10))
    reserved_amount: Mapped[int] = mapped_column(Integer)
    settled_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usage_status: Mapped[str] = mapped_column(String(16), default="UNKNOWN")
    status: Mapped[str] = mapped_column(String(16), default="RESERVED")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RunOutboxRow(Base):
    __tablename__ = "ai_run_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("ai_turns.id", ondelete="CASCADE"), unique=True
    )
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StudyTelemetryRow(Base):
    __tablename__ = "ai_study_telemetry_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(200), index=True)
    study_session_id: Mapped[str] = mapped_column(String(64), index=True)
    study_condition: Mapped[str] = mapped_column(String(16), index=True)
    task_code: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(48), index=True)
    screen_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    action_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    success: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    client_timestamp_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    event_meta: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ClaimStatus(StrEnum):
    CLAIMED = "CLAIMED"
    REPLAY = "REPLAY"
    CONFLICT = "CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    INACCESSIBLE = "INACCESSIBLE"


class QuotaExceededError(Exception):
    """Per-user concurrent run or daily token quota was exceeded atomically."""


class ConversationStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def create(self, owner_id: str) -> ConversationRow:
        if not owner_id.strip():
            raise ValueError("invalid conversation owner")
        now = datetime.now(UTC)
        row = ConversationRow(
            id=str(uuid4()),
            owner_id=owner_id,
            condition=None,
            version=0,
            busy=False,
            active_task_id=str(uuid4()),
            created_at=now,
            updated_at=now,
        )
        with self._sessions.begin() as session:
            session.add(row)
            session.flush()
            session.expunge(row)
        return row

    def record_study_events(
        self, owner_id: str, events: list[StudyTelemetryEventInput]
    ) -> int:
        if not owner_id.strip():
            raise ValueError("owner_id is required")
        now = datetime.now(UTC)
        rows = [
            StudyTelemetryRow(
                id=str(uuid4()),
                owner_id=owner_id,
                study_session_id=event.study_session_id,
                study_condition=event.study_condition,
                task_code=event.task_code,
                event_type=event.event_type,
                screen_name=event.screen_name,
                action_name=event.action_name,
                conversation_id=str(event.conversation_id)
                if event.conversation_id is not None
                else None,
                run_id=str(event.run_id) if event.run_id is not None else None,
                duration_ms=event.duration_ms,
                success=event.success,
                client_timestamp_ms=event.client_timestamp_ms,
                event_meta=dict(event.metadata) if event.metadata else None,
                created_at=now,
            )
            for event in events
        ]
        with self._sessions.begin() as session:
            session.add_all(rows)
        return len(rows)

    def get(self, owner_id: str, conversation_id: UUID) -> ConversationRow | None:
        with self._sessions() as session:
            row = session.scalar(
                select(ConversationRow).where(
                    ConversationRow.id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                )
            )
            if row is None:
                return None
            session.expunge(row)
            return row

    def list_by_owner(
        self, owner_id: str, limit: int = 50, *, q: str | None = None
    ) -> list[ConversationRow]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        stmt = select(ConversationRow).where(ConversationRow.owner_id == owner_id)
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    ConversationRow.title.ilike(pattern),
                    exists(
                        select(TurnRow.id).where(
                            TurnRow.conversation_id == ConversationRow.id,
                            TurnRow.prompt.ilike(pattern),
                        )
                    ),
                )
            )
        with self._sessions() as session:
            rows = list(
                session.scalars(
                    stmt.order_by(
                        ConversationRow.pinned.desc(),
                        ConversationRow.updated_at.desc(),
                    ).limit(limit)
                ).all()
            )
            for row in rows:
                session.expunge(row)
            return rows

    def update_conversation(
        self,
        owner_id: str,
        conversation_id: UUID,
        *,
        title: str | None = None,
        update_title: bool = False,
        pinned: bool | None = None,
    ) -> ConversationRow | None:
        now = datetime.now(UTC)
        with self._sessions.begin() as session:
            row = session.scalar(
                select(ConversationRow)
                .where(
                    ConversationRow.id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                )
                .with_for_update()
            )
            if row is None:
                return None
            if update_title:
                cleaned = (
                    title.strip()[:120]
                    if isinstance(title, str) and title.strip()
                    else None
                )
                row.title = cleaned
            if pinned is not None:
                row.pinned = bool(pinned)
            row.updated_at = now
            session.flush()
            session.expunge(row)
            return row

    def delete_conversation(self, owner_id: str, conversation_id: UUID) -> bool:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(ConversationRow.id).where(
                    ConversationRow.id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                )
            )
            if row is None:
                return False
            # Delete dependent turns explicitly for SQLite tests without PRAGMA foreign_keys=ON.
            turn_ids = list(
                session.scalars(
                    select(TurnRow.id).where(TurnRow.conversation_id == row)
                ).all()
            )
            if turn_ids:
                session.execute(
                    delete(QuotaReservationRow).where(
                        QuotaReservationRow.run_id.in_(turn_ids)
                    )
                )
                session.execute(
                    delete(RunOutboxRow).where(RunOutboxRow.run_id.in_(turn_ids))
                )
                session.execute(delete(TurnRow).where(TurnRow.conversation_id == row))
            session.execute(
                delete(ConversationRow).where(
                    ConversationRow.id == row,
                    ConversationRow.owner_id == owner_id,
                )
            )
            return True

    def list_turns(
        self,
        owner_id: str,
        conversation_id: UUID,
        *,
        limit: int = 50,
        before_version: int | None = None,
    ) -> tuple[ConversationRow | None, list[TurnRow], bool, UUID | None]:
        """Return owner-scoped paginated turns (ascending by version) and active run id."""
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        with self._sessions() as session:
            conversation = session.scalar(
                select(ConversationRow).where(
                    ConversationRow.id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                )
            )
            if conversation is None:
                return None, [], False, None
            active_id_str = session.scalar(
                select(TurnRow.id)
                .where(
                    TurnRow.conversation_id == conversation.id,
                    TurnRow.status.in_(("QUEUED", "RUNNING", "STREAMING")),
                )
                .order_by(TurnRow.version.desc())
                .limit(1)
            )
            stmt = select(TurnRow).where(TurnRow.conversation_id == conversation.id)
            if before_version is not None:
                stmt = stmt.where(TurnRow.version < before_version)
            rows = list(
                session.scalars(
                    stmt.order_by(TurnRow.version.desc()).limit(limit + 1)
                ).all()
            )
            has_more = len(rows) > limit
            page_rows = list(reversed(rows[:limit]))
            session.expunge(conversation)
            for row in page_rows:
                session.expunge(row)
            active_run_id = UUID(active_id_str) if active_id_str else None
            return conversation, page_rows, has_more, active_run_id

    def conversation_metadata(
        self, owner_id: str, conversation_ids: list[str]
    ) -> tuple[dict[str, str], dict[str, UUID]]:
        """Batch-fetch deterministic preview (first user prompt) and active run IDs."""
        if not conversation_ids:
            return {}, {}
        with self._sessions() as session:
            turn_rows = session.execute(
                select(
                    TurnRow.conversation_id,
                    TurnRow.version,
                    TurnRow.prompt,
                    TurnRow.id,
                    TurnRow.status,
                )
                .join(ConversationRow, TurnRow.conversation_id == ConversationRow.id)
                .where(
                    ConversationRow.owner_id == owner_id,
                    TurnRow.conversation_id.in_(conversation_ids),
                )
                .order_by(TurnRow.conversation_id, TurnRow.version.asc())
            ).all()
        previews: dict[str, str] = {}
        active_runs: dict[str, UUID] = {}
        for conv_id, _version, prompt, turn_id, status in turn_rows:
            if conv_id not in previews and isinstance(prompt, str) and prompt.strip():
                text = prompt.strip()
                previews[conv_id] = (
                    text if len(text) <= 120 else text[:119].rstrip() + "…"
                )
            if status in {"QUEUED", "RUNNING", "STREAMING"}:
                active_runs[conv_id] = UUID(turn_id)
        return previews, active_runs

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

    def get_turn(
        self, owner_id: str, conversation_id: UUID, run_id: UUID
    ) -> TurnRow | None:
        with self._sessions() as session:
            row = session.scalar(
                select(TurnRow)
                .join(ConversationRow, TurnRow.conversation_id == ConversationRow.id)
                .where(
                    ConversationRow.id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                    TurnRow.id == str(run_id),
                )
            )
            if row is None:
                return None
            session.expunge(row)
            return row

    def enqueue_run(
        self,
        owner_id: str,
        conversation_id: UUID,
        turn: TurnInput,
        prepared_context: dict[str, Any],
        *,
        fingerprint: str | None = None,
        daily_token_limit: int | None = None,
        max_concurrent_runs: int | None = None,
        reserved_tokens_per_run: int = RESERVED_TOKENS_PER_ACTIVE_RUN,
    ) -> tuple[ClaimStatus, TurnRow | None]:
        resolved_fp = fingerprint or turn_fingerprint(
            turn.message.strip(),
            turn.address_id,
            turn_type=turn.turn_type,
            selection_kind=turn.selection_kind,
            selected_ref=turn.selected_ref,
            control_action=turn.control_action,
        )
        attachments_payload = [
            att.model_dump(mode="json", exclude_none=True)
            for att in (turn.attachments or [])
        ] or None
        return self.claim(
            owner_id,
            conversation_id,
            turn.message_id,
            turn.expected_version,
            turn.message.strip(),
            address_id=turn.address_id,
            fingerprint=resolved_fp,
            new_task=turn.new_task,
            retry_failed=turn.retry_failed,
            lease_seconds=900,
            queued=True,
            prepared_context=prepared_context,
            attachments=attachments_payload,
            daily_token_limit=daily_token_limit,
            max_concurrent_runs=max_concurrent_runs,
            reserved_tokens_per_run=reserved_tokens_per_run,
        )

    def pending_publications(self, limit: int) -> list[RunOutboxRow]:
        with self._sessions() as session:
            rows = list(
                session.scalars(
                    select(RunOutboxRow)
                    .join(TurnRow, TurnRow.id == RunOutboxRow.run_id)
                    .where(
                        RunOutboxRow.published.is_(False), TurnRow.status == "QUEUED"
                    )
                    .order_by(RunOutboxRow.created_at)
                    .limit(limit)
                ).all()
            )
            for row in rows:
                session.expunge(row)
            return rows

    def mark_published(self, outbox_id: UUID) -> bool:
        with self._sessions.begin() as session:
            changed = session.scalar(
                update(RunOutboxRow)
                .where(
                    RunOutboxRow.id == str(outbox_id), RunOutboxRow.published.is_(False)
                )
                .values(published=True)
                .returning(RunOutboxRow.id)
            )
            return changed is not None

    def claim_run(
        self, run_id: UUID, worker_id: str, lease_seconds: int
    ) -> TurnRow | None:
        now = datetime.now(UTC)
        lease_until = now + timedelta(seconds=max(1, lease_seconds))
        with self._sessions.begin() as session:
            # Canonical lock order: ai_conversations -> ai_turns.
            turn_conv_id = session.scalar(
                select(TurnRow.conversation_id).where(TurnRow.id == str(run_id))
            )
            if turn_conv_id is None:
                return None
            conversation = session.scalar(
                select(ConversationRow)
                .where(ConversationRow.id == turn_conv_id)
                .with_for_update()
            )
            row = session.scalar(
                select(TurnRow).where(TurnRow.id == str(run_id)).with_for_update()
            )
            if (
                conversation is None
                or row is None
                or row.status != "QUEUED"
                or row.cancel_requested
                or not conversation.busy
                or conversation.version != row.version
            ):
                return None
            busy_exp = _as_utc(conversation.busy_until)
            if busy_exp is not None and busy_exp <= now:
                return None
            deadline = _as_utc(row.deadline_at)
            if deadline is not None and deadline <= now:
                return None
            effective_lease = (
                min(lease_until, deadline) if deadline is not None else lease_until
            )
            row.status = "RUNNING"
            row.worker_id = worker_id
            row.lease_epoch = (row.lease_epoch or 0) + 1
            row.lease_until = effective_lease
            row.started_at = row.started_at or now
            conversation.busy_until = max(
                effective_lease,
                busy_exp or effective_lease,
            )
            session.flush()
            session.expunge(row)
            return row

    def heartbeat_run(
        self,
        run_id: UUID,
        worker_id: str,
        lease_epoch: int,
        lease_seconds: int,
    ) -> bool:
        """Renew worker lease strictly fenced by (lease_epoch, worker_id, active status, deadline)."""
        now = datetime.now(UTC)
        new_lease = now + timedelta(seconds=max(1, lease_seconds))
        with self._sessions.begin() as session:
            turn_conv_id = session.scalar(
                select(TurnRow.conversation_id).where(TurnRow.id == str(run_id))
            )
            if turn_conv_id is None:
                METRICS.inc("stale_write_rejections_total")
                return False
            conversation = session.scalar(
                select(ConversationRow)
                .where(ConversationRow.id == turn_conv_id)
                .with_for_update()
            )
            row = session.scalar(
                select(TurnRow).where(TurnRow.id == str(run_id)).with_for_update()
            )
            if (
                row is None
                or row.status not in {"RUNNING", "STREAMING"}
                or row.worker_id != worker_id
                or (row.lease_epoch or 0) != lease_epoch
            ):
                METRICS.inc("stale_write_rejections_total")
                return False
            lease_exp = _as_utc(row.lease_until)
            deadline = _as_utc(row.deadline_at)
            if (lease_exp is not None and lease_exp <= now) or (
                deadline is not None and deadline <= now
            ):
                METRICS.inc("stale_write_rejections_total")
                return False
            effective_lease = (
                min(new_lease, deadline) if deadline is not None else new_lease
            )
            row.lease_until = effective_lease
            if conversation is not None and conversation.version == row.version:
                conversation.busy_until = effective_lease
            return True

    def inspect_run_state(self, run_id: UUID) -> dict[str, Any] | None:
        """Read-only inspection used on finish_run 0-row CAS miss to distinguish cancel/deadline vs stale worker."""
        with self._sessions() as session:
            row = session.get(TurnRow, str(run_id))
            if row is None:
                return None
            return {
                "status": row.status,
                "worker_id": row.worker_id,
                "lease_epoch": row.lease_epoch or 0,
                "cancel_requested": bool(row.cancel_requested),
                "cancel_requested_at": _as_utc(row.cancel_requested_at),
                "deadline_at": _as_utc(row.deadline_at),
                "lease_until": _as_utc(row.lease_until),
            }

    def finish_run(
        self,
        run_id: UUID,
        worker_id: str,
        reply: str,
        *,
        lease_epoch: int,
        prepared_override: dict[str, Any] | None = None,
    ) -> bool:
        now = datetime.now(UTC)
        if lease_epoch <= 0:
            METRICS.inc("stale_write_rejections_total")
            return False
        with self._sessions.begin() as session:
            # Canonical lock order: ai_conversations -> ai_turns -> ai_quota_reservations -> ai_user_quotas.
            turn_conv_id = session.scalar(
                select(TurnRow.conversation_id).where(TurnRow.id == str(run_id))
            )
            if turn_conv_id is None:
                return False
            conversation = session.scalar(
                select(ConversationRow)
                .where(ConversationRow.id == turn_conv_id)
                .with_for_update()
            )
            row = session.scalar(
                select(TurnRow).where(TurnRow.id == str(run_id)).with_for_update()
            )
            if (
                row is None
                or conversation is None
                or conversation.version != row.version
                or row.status not in {"RUNNING", "STREAMING"}
                or row.cancel_requested
            ):
                return False
            lease_exp = _as_utc(row.lease_until)
            if (
                row.worker_id != worker_id
                or (row.lease_epoch or 0) != lease_epoch
                or lease_exp is None
                or lease_exp <= now
            ):
                METRICS.inc("stale_write_rejections_total")
                return False
            deadline = _as_utc(row.deadline_at)
            if deadline is not None and now >= deadline:
                return False

            row.reply = bound_reply(reply)
            prepared = (
                prepared_override
                if prepared_override is not None
                else (row.prepared_context or {})
            )
            row.reply_meta = {
                "kind": prepared.get("reply_kind"),
                "requested_fields": prepared.get("requested_fields", []),
                "evidence_refs": prepared.get("evidence_refs", []),
                "ui_blocks": prepared.get("ui_blocks", []),
            }
            enriched_usage = _enrich_usage(
                prepared.get("usage", {}), usage_status="KNOWN"
            )
            row.usage = enriched_usage
            row.message_history = prepared.get("message_history")
            row.status = "COMPLETED"
            row.completed_at = now
            row.lease_until = None
            row.prepared_context = None
            conversation.busy = False
            conversation.busy_until = None
            conversation.updated_at = now
            if isinstance(prepared.get("issued_refs"), dict):
                conversation.issued_refs = prepared["issued_refs"]
            _settle_quota_reservation(
                session,
                run_id=row.id,
                owner_id=conversation.owner_id,
                usage=enriched_usage,
                usage_status="KNOWN",
                released=False,
                now=now,
            )
            METRICS.inc("runs_completed_total")
            started = _as_utc(row.started_at) or _as_utc(row.created_at)
            if started is not None:
                METRICS.observe_ms(
                    "run_latency_ms", (now - started).total_seconds() * 1000.0
                )
            return True

    def mark_streaming(
        self,
        run_id: UUID,
        worker_id: str,
        *,
        lease_epoch: int,
    ) -> bool:
        if lease_epoch <= 0:
            METRICS.inc("stale_write_rejections_total")
            return False
        now = datetime.now(UTC)
        with self._sessions.begin() as session:
            stmt = (
                update(TurnRow)
                .where(
                    TurnRow.id == str(run_id),
                    TurnRow.worker_id == worker_id,
                    TurnRow.lease_epoch == lease_epoch,
                    TurnRow.status == "RUNNING",
                    TurnRow.cancel_requested.is_(False),
                    TurnRow.lease_until.is_not(None),
                    TurnRow.lease_until > now,
                    or_(TurnRow.deadline_at.is_(None), TurnRow.deadline_at > now),
                )
                .values(status="STREAMING")
                .returning(TurnRow.id)
            )
            changed = session.scalar(stmt)
            return changed is not None

    def is_cancel_requested(
        self,
        run_id: UUID,
        worker_id: str,
        *,
        lease_epoch: int | None = None,
    ) -> bool:
        with self._sessions() as session:
            row = session.get(TurnRow, str(run_id))
            if (
                row is None
                or row.worker_id != worker_id
                or row.status not in {"RUNNING", "STREAMING"}
                or row.cancel_requested
            ):
                return True
            return lease_epoch is not None and (row.lease_epoch or 0) != lease_epoch

    def stop_run(
        self,
        run_id: UUID,
        worker_id: str,
        *,
        lease_epoch: int,
        cancelled: bool = False,
        timed_out: bool = False,
        error_reply: str | None = None,
        error_code: str | None = None,
        usage: dict[str, Any] | None = None,
        usage_status: str = "UNKNOWN",
        enable_timed_out_status: bool = False,
    ) -> bool:
        if lease_epoch <= 0:
            METRICS.inc("stale_write_rejections_total")
            return False
        now = datetime.now(UTC)
        with self._sessions.begin() as session:
            # Canonical lock order: ai_conversations -> ai_turns -> ai_quota_reservations -> ai_user_quotas.
            turn_conv_id = session.scalar(
                select(TurnRow.conversation_id).where(TurnRow.id == str(run_id))
            )
            if turn_conv_id is None:
                return False
            conversation = session.scalar(
                select(ConversationRow)
                .where(ConversationRow.id == turn_conv_id)
                .with_for_update()
            )
            row = session.scalar(
                select(TurnRow).where(TurnRow.id == str(run_id)).with_for_update()
            )
            lease_exp = _as_utc(row.lease_until) if row is not None else None
            if (
                row is None
                or row.status in TERMINAL_RUN_STATUSES
                or row.status not in {"RUNNING", "STREAMING"}
                or row.worker_id != worker_id
                or (row.lease_epoch or 0) != lease_epoch
                or lease_exp is None
                or lease_exp <= now
            ):
                METRICS.inc("stale_write_rejections_total")
                return False

            deadline = _as_utc(row.deadline_at)
            cancel_at = _as_utc(row.cancel_requested_at)
            is_cancelled_req = cancelled or bool(row.cancel_requested)
            is_past_deadline = timed_out or (deadline is not None and now >= deadline)
            # Precedence rule: CANCELLED wins when not past deadline or cancel_requested_at <= deadline_at.
            cancel_wins = is_cancelled_req and (
                not is_past_deadline
                or (
                    deadline is not None
                    and cancel_at is not None
                    and cancel_at <= deadline
                )
            )
            resolved_error_code = error_code
            if cancel_wins:
                final_status = "CANCELLED"
                resolved_error_code = None
            elif is_past_deadline:
                if enable_timed_out_status:
                    final_status = "TIMED_OUT"
                else:
                    final_status = "FAILED"
                resolved_error_code = resolved_error_code or "RUN_TIMED_OUT"
            else:
                final_status = "FAILED"

            merged_usage = _enrich_usage(
                {**(row.usage or {}), **(usage or {})},
                usage_status=usage_status,
                error_code=resolved_error_code,
            )
            row.status = final_status
            row.error_code = resolved_error_code
            row.completed_at = now
            row.lease_until = None
            row.prepared_context = None
            row.usage = merged_usage
            row.reply = (
                bound_reply(error_reply)
                if final_status != "CANCELLED"
                and isinstance(error_reply, str)
                and error_reply.strip()
                else None
            )
            if conversation is not None and conversation.version == row.version:
                conversation.busy = False
                conversation.busy_until = None
                conversation.updated_at = now
            if conversation is not None:
                _settle_quota_reservation(
                    session,
                    run_id=row.id,
                    owner_id=conversation.owner_id,
                    usage=merged_usage,
                    usage_status=usage_status,
                    released=False,
                    now=now,
                )
            if final_status == "CANCELLED":
                METRICS.inc("runs_cancelled_total")
                if cancel_at is not None:
                    METRICS.observe_ms(
                        "cancellation_latency_ms",
                        (now - cancel_at).total_seconds() * 1000.0,
                    )
            elif final_status == "TIMED_OUT":
                METRICS.inc("runs_timed_out_total")
            else:
                METRICS.inc("runs_failed_total")
            return True

    def get_run_status(self, run_id: UUID) -> str | None:
        with self._sessions() as session:
            row = session.get(TurnRow, str(run_id))
            return row.status if row is not None else None

    def recover_stale_leases(
        self,
        limit: int = 25,
        *,
        enable_timed_out_status: bool = True,
        allow_requeue: bool = True,
    ) -> dict[str, int]:
        """Multi-instance CAS Lease Recovery Sweeper (canonical lock order)."""
        now = datetime.now(UTC)
        stats = {"requeued": 0, "timed_out": 0, "cancelled": 0, "failed": 0}
        with self._sessions() as probe:
            candidates = list(
                probe.execute(
                    select(TurnRow.id, TurnRow.conversation_id, TurnRow.lease_epoch)
                    .join(
                        ConversationRow, TurnRow.conversation_id == ConversationRow.id
                    )
                    .where(
                        TurnRow.status.in_(tuple(ACTIVE_RUN_STATUSES)),
                        or_(
                            ConversationRow.busy_until <= now,
                            TurnRow.lease_until <= now,
                            TurnRow.deadline_at <= now,
                        ),
                    )
                    .order_by(TurnRow.created_at)
                    .limit(limit)
                ).all()
            )
        for turn_id, conv_id, expected_epoch in candidates:
            with self._sessions.begin() as session:
                is_pg = (
                    session.get_bind() is not None
                    and session.get_bind().dialect.name == "postgresql"
                )
                conv_q = select(ConversationRow).where(ConversationRow.id == conv_id)
                turn_q = select(TurnRow).where(TurnRow.id == turn_id)
                if is_pg:
                    conv_q = conv_q.with_for_update(skip_locked=True)
                    turn_q = turn_q.with_for_update(skip_locked=True)
                conversation = session.scalar(conv_q)
                if conversation is None:
                    continue
                row = session.scalar(turn_q)
                if (
                    row is None
                    or row.status not in ACTIVE_RUN_STATUSES
                    or (row.lease_epoch or 0) != (expected_epoch or 0)
                ):
                    continue
                deadline = _as_utc(row.deadline_at)
                lease_exp = _as_utc(row.lease_until)
                busy_exp = _as_utc(conversation.busy_until)
                past_deadline = deadline is not None and now >= deadline
                lease_expired = (lease_exp is not None and lease_exp <= now) or (
                    busy_exp is not None and busy_exp <= now
                )
                if not past_deadline and not lease_expired:
                    continue

                METRICS.inc("lease_expiries_total")
                cancel_at = _as_utc(row.cancel_requested_at)
                cancel_wins = bool(row.cancel_requested) and (
                    not past_deadline
                    or deadline is None
                    or (cancel_at is not None and cancel_at <= deadline)
                )

                # Branch 1: Cancel wins or past deadline -> terminal immediately.
                if cancel_wins or past_deadline:
                    if cancel_wins:
                        final_status = "CANCELLED"
                        err_code = None
                        stats["cancelled"] += 1
                        METRICS.inc("runs_cancelled_total")
                    else:
                        final_status = (
                            "TIMED_OUT" if enable_timed_out_status else "FAILED"
                        )
                        err_code = "RUN_TIMED_OUT"
                        stats["timed_out"] += 1
                        METRICS.inc(
                            "runs_timed_out_total"
                            if final_status == "TIMED_OUT"
                            else "runs_failed_total"
                        )
                    was_never_started = row.started_at is None
                    u_status = "KNOWN" if was_never_started else "UNKNOWN"
                    enriched = _enrich_usage(
                        row.usage or {},
                        usage_status=u_status,
                        error_code=err_code,
                    )
                    row.status = final_status
                    row.error_code = err_code
                    row.completed_at = now
                    row.lease_until = None
                    row.prepared_context = None
                    row.usage = enriched
                    if conversation.version == row.version:
                        conversation.busy = False
                        conversation.busy_until = None
                        conversation.updated_at = now
                    _settle_quota_reservation(
                        session,
                        run_id=row.id,
                        owner_id=conversation.owner_id,
                        usage=enriched,
                        usage_status=u_status,
                        released=was_never_started,
                        now=now,
                    )
                    continue

                # Branch 2: Lease expired before deadline with remaining retry budget -> re-queue.
                next_attempt = (row.attempt_count or 0) + 1
                max_att = max(1, row.max_attempts or 1)
                if (
                    allow_requeue
                    and row.status in {"RUNNING", "STREAMING"}
                    and next_attempt < max_att
                    and row.prepared_context is not None
                ):
                    row.status = "QUEUED"
                    row.lease_epoch = (row.lease_epoch or 0) + 1
                    row.attempt_count = next_attempt
                    row.worker_id = None
                    row.lease_until = None
                    if conversation.version == row.version:
                        conversation.busy = True
                        conversation.busy_until = (
                            deadline
                            if deadline is not None
                            else now + timedelta(seconds=DEFAULT_TURN_LEASE_SECONDS)
                        )
                        conversation.updated_at = now
                    # Outbox re-queue: reset existing row's published flag to avoid UNIQUE(run_id) violation.
                    existing_outbox = session.scalar(
                        select(RunOutboxRow).where(RunOutboxRow.run_id == row.id)
                    )
                    if existing_outbox is not None:
                        existing_outbox.published = False
                        existing_outbox.created_at = now
                    else:
                        session.add(
                            RunOutboxRow(
                                id=str(uuid4()),
                                run_id=row.id,
                                published=False,
                                created_at=now,
                            )
                        )
                    stats["requeued"] += 1
                    METRICS.inc("lease_requeues_total")
                    continue

                # Branch 3: Exhausted retry budget -> FAILED(WORKER_LEASE_EXPIRED) + UNKNOWN usage settlement.
                was_never_started = row.started_at is None
                u_status = "KNOWN" if was_never_started else "UNKNOWN"
                enriched = _enrich_usage(
                    row.usage or {},
                    usage_status=u_status,
                    error_code="WORKER_LEASE_EXPIRED",
                )
                row.status = "FAILED"
                row.error_code = "WORKER_LEASE_EXPIRED"
                row.completed_at = now
                row.lease_until = None
                row.prepared_context = None
                row.usage = enriched
                if conversation.version == row.version:
                    conversation.busy = False
                    conversation.busy_until = None
                    conversation.updated_at = now
                _settle_quota_reservation(
                    session,
                    run_id=row.id,
                    owner_id=conversation.owner_id,
                    usage=enriched,
                    usage_status=u_status,
                    released=was_never_started,
                    now=now,
                )
                stats["failed"] += 1
                METRICS.inc("runs_failed_total")
        return stats

    def expire_stale_runs(
        self,
        limit: int = 25,
        *,
        enable_timed_out_status: bool = True,
        allow_requeue: bool = False,
    ) -> int:
        stats = self.recover_stale_leases(
            limit=limit,
            enable_timed_out_status=enable_timed_out_status,
            allow_requeue=allow_requeue,
        )
        return sum(stats.values())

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

    def cancel_run(
        self, owner_id: str, conversation_id: UUID, run_id: UUID
    ) -> TurnRow | None:
        now = datetime.now(UTC)
        with self._sessions.begin() as session:
            # Canonical lock order: ai_conversations -> ai_turns -> ai_quota_reservations -> ai_user_quotas.
            conversation = session.scalar(
                select(ConversationRow)
                .where(
                    ConversationRow.id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                )
                .with_for_update()
            )
            if conversation is None:
                return None
            row = session.scalar(
                select(TurnRow)
                .where(
                    TurnRow.id == str(run_id),
                    TurnRow.conversation_id == str(conversation_id),
                )
                .with_for_update()
            )
            if row is None:
                return None
            if row.status == "QUEUED":
                row.cancel_requested = True
                row.cancel_requested_at = row.cancel_requested_at or now
                row.status = "CANCELLED"
                row.completed_at = now
                row.lease_until = None
                row.usage = _enrich_usage(row.usage or {}, usage_status="KNOWN")
                if conversation.version == row.version:
                    conversation.busy = False
                    conversation.busy_until = None
                    conversation.updated_at = now
                _settle_quota_reservation(
                    session,
                    run_id=row.id,
                    owner_id=owner_id,
                    usage=row.usage,
                    usage_status="KNOWN",
                    released=True,
                    now=now,
                )
                METRICS.inc("runs_cancelled_total")
                METRICS.observe_ms("cancellation_latency_ms", 0.0)
            elif row.status in {"RUNNING", "STREAMING"}:
                row.cancel_requested = True
                row.cancel_requested_at = row.cancel_requested_at or now
            session.flush()
            session.expunge(row)
            return row

    def preflight(
        self,
        owner_id: str,
        conversation_id: UUID,
        message_id: UUID,
        expected_version: int,
        prompt: str,
        address_id: UUID | None = None,
        *,
        fingerprint: str | None = None,
        new_task: bool = False,
        retry_failed: bool = False,
    ) -> tuple[ClaimStatus, TurnRow | None]:
        """Inspect ownership, replay, or version conflict before upstream address reads."""
        if not 0 <= expected_version or not 1 <= len(prompt.strip()) <= 4000:
            return ClaimStatus.CONFLICT, None
        conversation_key = str(conversation_id)
        expected_fp = fingerprint or turn_fingerprint(prompt, address_id)
        with self._sessions() as session:
            conversation = session.scalar(
                select(ConversationRow).where(
                    ConversationRow.id == conversation_key,
                    ConversationRow.owner_id == owner_id,
                )
            )
            if conversation is None:
                return ClaimStatus.INACCESSIBLE, None
            replay = session.scalar(
                select(TurnRow).where(
                    TurnRow.conversation_id == conversation_key,
                    TurnRow.message_id == str(message_id),
                )
            )
            if replay is not None:
                if not _matches_replay(replay, prompt, expected_fp, address_id):
                    return ClaimStatus.CONFLICT, None
                if retry_failed and replay.status in {
                    "FAILED",
                    "TIMED_OUT",
                    "CANCELLED",
                }:
                    now = datetime.now(UTC)
                    lease_exp = _as_utc(conversation.busy_until)
                    lease_expired = (
                        conversation.busy and lease_exp is not None and lease_exp <= now
                    )
                    if conversation.busy and not lease_expired:
                        return ClaimStatus.CONFLICT, None
                    return ClaimStatus.CLAIMED, None
                session.expunge(replay)
                return ClaimStatus.REPLAY, replay
            now = datetime.now(UTC)
            lease_exp = _as_utc(conversation.busy_until)
            lease_expired = (
                conversation.busy and lease_exp is not None and lease_exp <= now
            )
            if (conversation.busy and not lease_expired) or (
                conversation.version != expected_version
            ):
                return ClaimStatus.CONFLICT, None
            if new_task and not _can_start_new_task(
                session, conversation_key, lease_expired
            ):
                return ClaimStatus.CONFLICT, None
            return ClaimStatus.CLAIMED, None

    def claim(
        self,
        owner_id: str,
        conversation_id: UUID,
        message_id: UUID,
        expected_version: int,
        prompt: str,
        *,
        address_id: UUID | None = None,
        fingerprint: str | None = None,
        lease_seconds: int = DEFAULT_TURN_LEASE_SECONDS,
        new_task: bool = False,
        retry_failed: bool = False,
        queued: bool = False,
        prepared_context: dict[str, Any] | None = None,
        attachments: list[dict[str, Any]] | None = None,
        daily_token_limit: int | None = None,
        max_concurrent_runs: int | None = None,
        reserved_tokens_per_run: int = RESERVED_TOKENS_PER_ACTIVE_RUN,
        deadline_seconds: int | None = None,
        max_attempts: int = 3,
    ) -> tuple[ClaimStatus, TurnRow | None]:
        if not 0 <= expected_version or not 1 <= len(prompt.strip()) <= 4000:
            return ClaimStatus.CONFLICT, None
        conversation_key = str(conversation_id)
        message_key = str(message_id)
        expected_fp = fingerprint or turn_fingerprint(prompt, address_id)
        now = datetime.now(UTC)
        lease_until = now + timedelta(seconds=max(1, lease_seconds))
        effective_deadline_s = (
            max(1, deadline_seconds)
            if deadline_seconds is not None
            else max(60, lease_seconds)
        )
        deadline_at = now + timedelta(seconds=effective_deadline_s)
        today_vn = _vn_date_str(now)
        with self._sessions.begin() as session:
            # Canonical lock order: ai_conversations -> ai_turns -> ai_quota_reservations -> ai_user_quotas.
            conversation = session.scalar(
                select(ConversationRow)
                .where(
                    ConversationRow.id == conversation_key,
                    ConversationRow.owner_id == owner_id,
                )
                .with_for_update()
            )
            if conversation is None:
                return ClaimStatus.INACCESSIBLE, None
            replay = session.scalar(
                select(TurnRow)
                .where(
                    TurnRow.conversation_id == conversation_key,
                    TurnRow.message_id == message_key,
                )
                .with_for_update()
            )
            if replay is not None:
                if not _matches_replay(replay, prompt, expected_fp, address_id):
                    return ClaimStatus.CONFLICT, None
                if retry_failed and replay.status in {
                    "FAILED",
                    "TIMED_OUT",
                    "CANCELLED",
                }:
                    lease_exp = _as_utc(conversation.busy_until)
                    lease_expired = (
                        conversation.busy and lease_exp is not None and lease_exp <= now
                    )
                    if conversation.busy and not lease_expired:
                        return ClaimStatus.CONFLICT, None
                    quota_row_retry: UserQuotaRow | None = None
                    existing_res: QuotaReservationRow | None = None
                    reserve_retry = 0
                    if (
                        daily_token_limit is not None
                        and max_concurrent_runs is not None
                    ):
                        # Canonical lock order: ai_conversations -> ai_turns -> ai_quota_reservations -> ai_user_quotas.
                        existing_res = session.scalar(
                            select(QuotaReservationRow)
                            .where(QuotaReservationRow.run_id == replay.id)
                            .with_for_update()
                        )
                        quota_row_retry = _lock_or_create_user_quota(
                            session, owner_id, today_vn, now
                        )
                        allowed, reason = _evaluate_user_quota(
                            session,
                            owner_id,
                            daily_token_limit=daily_token_limit,
                            max_concurrent_runs=max_concurrent_runs,
                            reserved_tokens_per_run=reserved_tokens_per_run,
                            now=now,
                            quota_row=quota_row_retry,
                        )
                        if not allowed:
                            raise QuotaExceededError(
                                reason
                                or "Bạn đã đạt hạn mức lượt chạy đồng thời hoặc token trong ngày. Vui lòng thử lại sau."
                            )
                        reserve_retry = max(
                            0, min(reserved_tokens_per_run, daily_token_limit)
                        )
                    replay.status = "QUEUED" if queued else "RUNNING"
                    replay.reply = None
                    replay.reply_meta = None
                    replay.error_code = None
                    replay.cancel_requested = False
                    replay.cancel_requested_at = None
                    replay.completed_at = None
                    replay.worker_id = None
                    replay.attempt_count = 0
                    replay.lease_epoch = (replay.lease_epoch or 0) + 1
                    replay.lease_until = None if queued else lease_until
                    replay.deadline_at = deadline_at
                    replay.prepared_context = prepared_context if queued else None
                    replay.started_at = None if queued else now
                    if attachments is not None:
                        replay.attachments = attachments
                    conversation.busy = True
                    conversation.busy_until = lease_until
                    conversation.updated_at = now
                    if quota_row_retry is not None:
                        if existing_res is not None:
                            existing_res.quota_date = today_vn
                            existing_res.reserved_amount = reserve_retry
                            existing_res.settled_amount = None
                            existing_res.usage_status = "UNKNOWN"
                            existing_res.status = "RESERVED"
                            existing_res.expires_at = deadline_at + timedelta(
                                seconds=60
                            )
                            existing_res.reconciled_at = None
                        else:
                            session.add(
                                QuotaReservationRow(
                                    id=str(uuid4()),
                                    run_id=replay.id,
                                    owner_id=owner_id,
                                    quota_date=today_vn,
                                    reserved_amount=reserve_retry,
                                    settled_amount=None,
                                    usage_status="UNKNOWN",
                                    status="RESERVED",
                                    expires_at=deadline_at + timedelta(seconds=60),
                                    created_at=now,
                                )
                            )
                        quota_row_retry.active_runs = (
                            quota_row_retry.active_runs or 0
                        ) + 1
                        quota_row_retry.reserved_tokens = (
                            quota_row_retry.reserved_tokens or 0
                        ) + reserve_retry
                        quota_row_retry.updated_at = now
                    if queued:
                        outbox = session.scalar(
                            select(RunOutboxRow).where(RunOutboxRow.run_id == replay.id)
                        )
                        if outbox is not None:
                            outbox.published = False
                            outbox.created_at = now
                        else:
                            session.add(
                                RunOutboxRow(
                                    id=str(uuid4()),
                                    run_id=replay.id,
                                    published=False,
                                    created_at=now,
                                )
                            )
                    session.flush()
                    session.expunge(replay)
                    return ClaimStatus.CLAIMED, replay
                session.expunge(replay)
                return ClaimStatus.REPLAY, replay
            lease_exp = _as_utc(conversation.busy_until)
            lease_expired = (
                conversation.busy and lease_exp is not None and lease_exp <= now
            )
            if (conversation.busy and not lease_expired) or (
                conversation.version != expected_version
            ):
                return ClaimStatus.CONFLICT, None

            task_id = conversation.active_task_id or conversation.id
            if new_task:
                if not _can_start_new_task(session, conversation_key, lease_expired):
                    return ClaimStatus.CONFLICT, None
                task_id = str(uuid4())

            quota_row: UserQuotaRow | None = None
            reserve_amount = 0
            if daily_token_limit is not None and max_concurrent_runs is not None:
                quota_row = _lock_or_create_user_quota(session, owner_id, today_vn, now)
                allowed, reason = _evaluate_user_quota(
                    session,
                    owner_id,
                    daily_token_limit=daily_token_limit,
                    max_concurrent_runs=max_concurrent_runs,
                    reserved_tokens_per_run=reserved_tokens_per_run,
                    now=now,
                    quota_row=quota_row,
                )
                if not allowed:
                    raise QuotaExceededError(
                        reason
                        or "Bạn đã đạt hạn mức lượt chạy đồng thời hoặc token trong ngày. Vui lòng thử lại sau."
                    )
                reserve_amount = max(0, min(reserved_tokens_per_run, daily_token_limit))

            next_version = expected_version + 1
            conv_updates: dict[str, Any] = {
                "version": next_version,
                "busy": True,
                "busy_until": lease_until,
                "active_task_id": task_id,
                "updated_at": now,
            }
            if next_version == 1 and not conversation.title:
                conv_updates["title"] = _auto_title(prompt)
            claimed_id = session.scalar(
                update(ConversationRow)
                .where(
                    ConversationRow.id == conversation_key,
                    ConversationRow.owner_id == owner_id,
                    ConversationRow.version == expected_version,
                    or_(
                        ConversationRow.busy.is_(False),
                        ConversationRow.busy_until <= now,
                    ),
                )
                .values(**conv_updates)
                .returning(ConversationRow.id)
                .execution_options(synchronize_session=False)
            )
            if claimed_id is None:
                return ClaimStatus.CONFLICT, None
            if lease_expired:
                stale_turns = list(
                    session.scalars(
                        select(TurnRow)
                        .where(
                            TurnRow.conversation_id == conversation_key,
                            TurnRow.status.in_(tuple(ACTIVE_RUN_STATUSES)),
                        )
                        .with_for_update()
                    ).all()
                )
                for st in stale_turns:
                    st.status = "FAILED"
                    st.error_code = "WORKER_LEASE_EXPIRED"
                    st.completed_at = now
                    st.lease_until = None
                    st.reply = "Phiên xử lý trước đã hết thời gian chờ."
                    st.usage = _enrich_usage(
                        st.usage or {},
                        usage_status="UNKNOWN" if st.started_at else "KNOWN",
                        error_code="WORKER_LEASE_EXPIRED",
                    )
                    _settle_quota_reservation(
                        session,
                        run_id=st.id,
                        owner_id=owner_id,
                        usage=st.usage,
                        usage_status="UNKNOWN" if st.started_at else "KNOWN",
                        released=st.started_at is None,
                        now=now,
                        locked_quota_row=quota_row,
                    )
            turn = TurnRow(
                id=str(uuid4()),
                conversation_id=conversation_key,
                task_id=task_id,
                message_id=message_key,
                version=next_version,
                prompt=prompt,
                attachments=attachments,
                fingerprint=expected_fp,
                status="QUEUED" if queued else "RUNNING",
                prepared_context=prepared_context if queued else None,
                lease_epoch=1,
                deadline_at=deadline_at,
                attempt_count=0,
                max_attempts=max(1, max_attempts),
                usage={},
                started_at=None if queued else now,
                created_at=now,
            )
            session.add(turn)
            session.flush()
            if quota_row is not None:
                session.add(
                    QuotaReservationRow(
                        id=str(uuid4()),
                        run_id=turn.id,
                        owner_id=owner_id,
                        quota_date=today_vn,
                        reserved_amount=reserve_amount,
                        settled_amount=None,
                        usage_status="UNKNOWN",
                        status="RESERVED",
                        expires_at=deadline_at + timedelta(seconds=60),
                        created_at=now,
                    )
                )
                quota_row.active_runs = (quota_row.active_runs or 0) + 1
                quota_row.reserved_tokens = (
                    quota_row.reserved_tokens or 0
                ) + reserve_amount
                quota_row.updated_at = now
            if queued:
                session.add(
                    RunOutboxRow(
                        id=str(uuid4()), run_id=turn.id, published=False, created_at=now
                    )
                )
            session.expunge(turn)
            return ClaimStatus.CLAIMED, turn

    def finish(
        self,
        owner_id: str,
        conversation_id: UUID,
        message_id: UUID,
        reply: str,
        usage: dict[str, Any],
        failed: bool = False,
        message_history: list[dict[str, Any]] | None = None,
        reply_meta: dict[str, Any] | None = None,
        issued_refs: dict[str, dict[str, str]] | None = None,
    ) -> bool:
        conversation_key = str(conversation_id)
        with self._sessions.begin() as session:
            conversation = session.scalar(
                select(ConversationRow.id).where(
                    ConversationRow.id == conversation_key,
                    ConversationRow.owner_id == owner_id,
                )
            )
            if conversation is None:
                return False
            turn = session.scalar(
                select(TurnRow).where(
                    TurnRow.conversation_id == conversation_key,
                    TurnRow.message_id == str(message_id),
                    TurnRow.status == "RUNNING",
                )
            )
            if turn is None:
                return False
            values: dict[str, Any] = {
                "busy": False,
                "busy_until": None,
                "updated_at": datetime.now(UTC),
            }
            if issued_refs is not None:
                values["issued_refs"] = issued_refs
            released_id = session.scalar(
                update(ConversationRow)
                .where(
                    ConversationRow.id == conversation_key,
                    ConversationRow.owner_id == owner_id,
                    ConversationRow.version == turn.version,
                    ConversationRow.busy.is_(True),
                )
                .values(**values)
                .returning(ConversationRow.id)
                .execution_options(synchronize_session=False)
            )
            if released_id is None:
                return False
            now = datetime.now(UTC)
            u_status = "KNOWN" if not failed else "ESTIMATED"
            enriched = _enrich_usage(usage, usage_status=u_status)
            turn.reply = bound_reply(reply)
            turn.reply_meta = reply_meta
            turn.usage = enriched
            turn.message_history = message_history
            turn.status = "FAILED" if failed else "COMPLETED"
            turn.completed_at = now
            turn.lease_until = None
            _settle_quota_reservation(
                session,
                run_id=turn.id,
                owner_id=owner_id,
                usage=enriched,
                usage_status=u_status,
                released=False,
                now=now,
            )
            METRICS.inc("runs_failed_total" if failed else "runs_completed_total")
            return True

    def history(
        self, owner_id: str, conversation_id: UUID, limit: int = 8
    ) -> list[dict[str, Any]] | None:
        if not 1 <= limit <= 50:
            raise ValueError("limit must be between 1 and 50")
        with self._sessions() as session:
            owned = session.scalar(
                select(ConversationRow.id).where(
                    ConversationRow.id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                )
            )
            if owned is None:
                return None
            rows = session.scalars(
                select(TurnRow)
                .where(
                    TurnRow.conversation_id == str(conversation_id),
                    TurnRow.status == "COMPLETED",
                )
                .order_by(TurnRow.version.desc())
                .limit(limit)
            ).all()
            messages: list[dict[str, Any]] = []
            for row in reversed(rows):
                meta_kind = (
                    row.reply_meta.get("kind")
                    if isinstance(row.reply_meta, dict)
                    else None
                )
                if meta_kind == "safety_escalation":
                    # Do not carry prior emergency hazard turns into later unrelated turns.
                    continue
                if row.message_history:
                    messages.extend(row.message_history)
            return messages

    def sum_usage(
        self, owner_id: str, conversation_id: UUID, task_id: str | None = None
    ) -> dict[str, int]:
        with self._sessions() as session:
            stmt = (
                select(TurnRow.usage)
                .join(ConversationRow, TurnRow.conversation_id == ConversationRow.id)
                .where(
                    ConversationRow.id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                )
            )
            if task_id is not None:
                stmt = stmt.where(TurnRow.task_id == task_id)
            usages = session.scalars(stmt).all()
        totals = {"requests": 0, "total_tokens": 0, "tool_calls": 0}
        for usage in usages:
            if not isinstance(usage, dict):
                continue
            totals["requests"] += _int_metric(usage.get("requests"))
            totals["total_tokens"] += _int_metric(
                usage.get("input_tokens")
            ) + _int_metric(usage.get("output_tokens"))
            totals["tool_calls"] += _int_metric(usage.get("tool_calls"))
        return totals


def _enrich_usage(
    usage: dict[str, Any],
    *,
    usage_status: str,
    error_code: str | None = None,
) -> dict[str, Any]:
    out = dict(usage)
    in_tok = _int_metric(out.get("input_tokens"))
    out_tok = _int_metric(out.get("output_tokens"))
    total_tok = in_tok + out_tok
    model = out.get("model") if isinstance(out.get("model"), str) else None
    out["total_tokens"] = total_tok
    out["usage_status"] = usage_status
    out["estimated_cost_usd"] = estimate_cost_usd(in_tok, out_tok, model)
    if error_code:
        out["error_code"] = error_code
    return out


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


def _can_start_new_task(
    session: Session, conversation_key: str, lease_expired: bool
) -> bool:
    latest = session.scalar(
        select(TurnRow)
        .where(TurnRow.conversation_id == conversation_key)
        .order_by(TurnRow.version.desc())
        .limit(1)
    )
    if latest is None:
        return False
    if latest.status == "RUNNING" and not lease_expired:
        return False
    latest_kind = (
        (latest.reply_meta or {}).get("kind")
        if isinstance(latest.reply_meta, dict)
        else None
    )
    return latest_kind != "clarification"


def _matches_replay(
    replay: TurnRow, prompt: str, fingerprint: str, address_id: UUID | None
) -> bool:
    if replay.fingerprint is not None:
        return replay.fingerprint == fingerprint
    return replay.prompt == prompt and address_id is None


def _auto_title(prompt: str, limit: int = 60) -> str:
    cleaned = " ".join(prompt.strip().split())
    if len(cleaned) <= limit:
        return cleaned
    cutoff = limit - 1
    split_at = cleaned.rfind(" ", 0, cutoff)
    if split_at >= limit // 2:
        return cleaned[:split_at].rstrip() + "…"
    return cleaned[:cutoff] + "…"


def _int_metric(value: object) -> int:
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool) and value > 0
        else 0
    )
