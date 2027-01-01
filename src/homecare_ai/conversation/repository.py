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
    Integer,
    String,
    UniqueConstraint,
    delete,
    exists,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from homecare_ai.conversation.schemas import StudyTelemetryEventInput, TurnInput

DEFAULT_TURN_LEASE_SECONDS = 330
RESERVED_TOKENS_PER_ACTIVE_RUN = 15_000
_VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def _vn_day_start_utc(now: datetime | None = None) -> datetime:
    current = now if now is not None else datetime.now(UTC)
    local_midnight = current.astimezone(_VIETNAM_TZ).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return local_midnight.astimezone(UTC)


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
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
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
        with self._sessions.begin() as session:
            changed = session.scalar(
                update(TurnRow)
                .where(
                    TurnRow.id == str(run_id),
                    TurnRow.status == "QUEUED",
                    exists(
                        select(ConversationRow.id).where(
                            ConversationRow.id == TurnRow.conversation_id,
                            ConversationRow.busy.is_(True),
                            ConversationRow.busy_until > now,
                            ConversationRow.version == TurnRow.version,
                        )
                    ),
                )
                .values(
                    status="RUNNING",
                    worker_id=worker_id,
                    lease_until=now + timedelta(seconds=max(1, lease_seconds)),
                    started_at=now,
                )
                .returning(TurnRow.id)
                .execution_options(synchronize_session=False)
            )
            if changed is None:
                return None
            row = session.get(TurnRow, changed)
            assert row is not None
            conversation = session.get(ConversationRow, row.conversation_id)
            if conversation is not None and conversation.version == row.version:
                conversation.busy_until = now + timedelta(seconds=max(1, lease_seconds))
            session.expunge(row)
            return row

    def finish_run(
        self,
        run_id: UUID,
        worker_id: str,
        reply: str,
        *,
        prepared_override: dict[str, Any] | None = None,
    ) -> bool:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(TurnRow).where(TurnRow.id == str(run_id)).with_for_update()
            )
            if (
                row is None
                or row.status not in {"RUNNING", "STREAMING"}
                or row.worker_id != worker_id
                or row.cancel_requested
            ):
                return False
            conversation = session.get(ConversationRow, row.conversation_id)
            if conversation is None or conversation.version != row.version:
                return False
            now = datetime.now(UTC)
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
            row.usage = prepared.get("usage", {})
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
            return True

    def mark_streaming(self, run_id: UUID, worker_id: str) -> bool:
        with self._sessions.begin() as session:
            changed = session.scalar(
                update(TurnRow)
                .where(
                    TurnRow.id == str(run_id),
                    TurnRow.worker_id == worker_id,
                    TurnRow.status == "RUNNING",
                    TurnRow.cancel_requested.is_(False),
                )
                .values(status="STREAMING")
                .returning(TurnRow.id)
            )
            return changed is not None

    def is_cancel_requested(self, run_id: UUID, worker_id: str) -> bool:
        with self._sessions() as session:
            row = session.get(TurnRow, str(run_id))
            return (
                row is None
                or row.worker_id != worker_id
                or row.status not in {"RUNNING", "STREAMING"}
                or row.cancel_requested
            )

    def stop_run(
        self,
        run_id: UUID,
        worker_id: str,
        *,
        cancelled: bool,
        error_reply: str | None = None,
        error_code: str | None = None,
    ) -> bool:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(TurnRow)
                .where(TurnRow.id == str(run_id), TurnRow.worker_id == worker_id)
                .with_for_update()
            )
            if row is None or row.status not in {"RUNNING", "STREAMING"}:
                return False
            now = datetime.now(UTC)
            is_cancelled = cancelled or row.cancel_requested
            row.status = "CANCELLED" if is_cancelled else "FAILED"
            row.completed_at = now
            row.lease_until = None
            row.prepared_context = None
            row.reply = (
                bound_reply(error_reply)
                if not is_cancelled
                and isinstance(error_reply, str)
                and error_reply.strip()
                else None
            )
            if not is_cancelled and isinstance(error_code, str) and error_code:
                row.usage = {**(row.usage or {}), "error_code": error_code}
            conversation = session.get(ConversationRow, row.conversation_id)
            if conversation is not None and conversation.version == row.version:
                conversation.busy = False
                conversation.busy_until = None
                conversation.updated_at = now
            return True

    def get_run_status(self, run_id: UUID) -> str | None:
        with self._sessions() as session:
            row = session.get(TurnRow, str(run_id))
            return row.status if row is not None else None

    def expire_stale_runs(self, limit: int = 25) -> int:
        now = datetime.now(UTC)
        expired = 0
        with self._sessions.begin() as session:
            rows = session.scalars(
                select(TurnRow)
                .join(ConversationRow, TurnRow.conversation_id == ConversationRow.id)
                .where(
                    TurnRow.status.in_(("QUEUED", "RUNNING", "STREAMING")),
                    or_(
                        ConversationRow.busy_until <= now,
                        TurnRow.lease_until <= now,
                    ),
                )
                .order_by(TurnRow.created_at)
                .limit(limit)
                .with_for_update()
            ).all()
            for row in rows:
                row.status = "CANCELLED" if row.cancel_requested else "FAILED"
                row.completed_at = now
                row.lease_until = None
                row.prepared_context = None
                conversation = session.get(ConversationRow, row.conversation_id)
                if conversation is not None and conversation.version == row.version:
                    conversation.busy = False
                    conversation.busy_until = None
                    conversation.updated_at = now
                expired += 1
        return expired

    def cancel_run(
        self, owner_id: str, conversation_id: UUID, run_id: UUID
    ) -> TurnRow | None:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(TurnRow)
                .join(ConversationRow, ConversationRow.id == TurnRow.conversation_id)
                .where(
                    TurnRow.id == str(run_id),
                    TurnRow.conversation_id == str(conversation_id),
                    ConversationRow.owner_id == owner_id,
                )
                .with_for_update()
            )
            if row is None:
                return None
            if row.status == "QUEUED":
                now = datetime.now(UTC)
                row.status = "CANCELLED"
                row.completed_at = now
                conversation = session.get(ConversationRow, row.conversation_id)
                assert conversation is not None
                conversation.busy = False
                conversation.busy_until = None
                conversation.updated_at = now
            elif row.status in {"RUNNING", "STREAMING"}:
                row.cancel_requested = True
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
        queued: bool = False,
        prepared_context: dict[str, Any] | None = None,
        attachments: list[dict[str, Any]] | None = None,
        daily_token_limit: int | None = None,
        max_concurrent_runs: int | None = None,
        reserved_tokens_per_run: int = RESERVED_TOKENS_PER_ACTIVE_RUN,
    ) -> tuple[ClaimStatus, TurnRow | None]:
        if not 0 <= expected_version or not 1 <= len(prompt.strip()) <= 4000:
            return ClaimStatus.CONFLICT, None
        conversation_key = str(conversation_id)
        message_key = str(message_id)
        expected_fp = fingerprint or turn_fingerprint(prompt, address_id)
        now = datetime.now(UTC)
        lease_until = now + timedelta(seconds=max(1, lease_seconds))
        with self._sessions.begin() as session:
            # Serialize per-owner quota checks and run claims across conversations.
            bind = session.get_bind()
            if (
                (daily_token_limit is not None or max_concurrent_runs is not None)
                and bind is not None
                and bind.dialect.name == "postgresql"
            ):
                session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext(:owner_id))"),
                    {"owner_id": owner_id},
                )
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
                    TurnRow.message_id == message_key,
                )
            )
            if replay is not None:
                if not _matches_replay(replay, prompt, expected_fp, address_id):
                    return ClaimStatus.CONFLICT, None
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
            if daily_token_limit is not None and max_concurrent_runs is not None:
                allowed, reason = _evaluate_user_quota(
                    session,
                    owner_id,
                    daily_token_limit=daily_token_limit,
                    max_concurrent_runs=max_concurrent_runs,
                    reserved_tokens_per_run=reserved_tokens_per_run,
                    now=now,
                )
                if not allowed:
                    raise QuotaExceededError(
                        reason
                        or "Bạn đã đạt hạn mức lượt chạy đồng thời hoặc token trong ngày. Vui lòng thử lại sau."
                    )

            task_id = conversation.active_task_id or conversation.id
            if new_task:
                if not _can_start_new_task(session, conversation_key, lease_expired):
                    return ClaimStatus.CONFLICT, None
                task_id = str(uuid4())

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
                session.execute(
                    update(TurnRow)
                    .where(
                        TurnRow.conversation_id == conversation_key,
                        TurnRow.status.in_(("QUEUED", "RUNNING", "STREAMING")),
                    )
                    .values(
                        status="FAILED",
                        reply="Phiên xử lý trước đã hết thời gian chờ.",
                        usage={"error_type": "StaleLeaseExpired"},
                    )
                    .execution_options(synchronize_session=False)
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
                usage={},
                created_at=now,
            )
            session.add(turn)
            session.flush()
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
            turn.reply = bound_reply(reply)
            turn.reply_meta = reply_meta
            turn.usage = usage
            turn.message_history = message_history
            turn.status = "FAILED" if failed else "COMPLETED"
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


def _evaluate_user_quota(
    session: Session,
    owner_id: str,
    *,
    daily_token_limit: int,
    max_concurrent_runs: int,
    reserved_tokens_per_run: int = RESERVED_TOKENS_PER_ACTIVE_RUN,
    now: datetime | None = None,
) -> tuple[bool, str | None]:
    """Evaluate per-user concurrent active runs and daily token budget in Vietnam TZ."""
    current = now if now is not None else datetime.now(UTC)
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
                TurnRow.status.in_(("QUEUED", "RUNNING", "STREAMING")),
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
        if row_status in {"QUEUED", "RUNNING", "STREAMING"} and not is_stale:
            active_count += 1
            # Reserve budget for non-expired in-flight runs so concurrent calls cannot burst past cap.
            daily_tokens += (
                max(turn_tokens, effective_reserve) if is_today else effective_reserve
            )
        elif is_today:
            daily_tokens += turn_tokens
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
