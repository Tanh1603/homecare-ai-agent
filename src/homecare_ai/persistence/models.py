"""SQLAlchemy ORM models, status constants, and deterministic helpers for HomeCare AI persistence."""

import hashlib
import json
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID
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
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DEFAULT_TURN_LEASE_SECONDS = 330
RESERVED_TOKENS_PER_ACTIVE_RUN = 15_000
TERMINAL_RUN_STATUSES = frozenset({"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"})
ACTIVE_RUN_STATUSES = frozenset({"QUEUED", "RUNNING", "STREAMING"})
_VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
MAX_REPLY_CHARS = 12000


def _vn_day_start_utc(now: datetime | None = None) -> datetime:
    current = now if now is not None else datetime.now(UTC)
    local_midnight = current.astimezone(_VIETNAM_TZ).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return local_midnight.astimezone(UTC)


def _vn_date_str(now: datetime | None = None) -> str:
    current = now if now is not None else datetime.now(UTC)
    return current.astimezone(_VIETNAM_TZ).date().isoformat()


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
