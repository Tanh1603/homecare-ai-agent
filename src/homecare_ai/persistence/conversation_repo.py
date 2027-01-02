"""Layer 5 Persistence Aggregate: Conversation CRUD, turn history, metadata, and study telemetry."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.orm import Session, sessionmaker

from homecare_ai.conversation.schemas import StudyTelemetryEventInput
from homecare_ai.persistence.models import (
    ACTIVE_RUN_STATUSES,
    ConversationRow,
    QuotaReservationRow,
    RunOutboxRow,
    StudyTelemetryRow,
    TurnRow,
)
from homecare_ai.persistence.quota_repo import (
    _int_metric,
    _settle_locked_reservation,
)


class ConversationRepo:
    """Repository for ai_conversations, message history, and study telemetry."""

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

    def delete_conversation_with_active_runs(
        self, owner_id: str, conversation_id: UUID
    ) -> tuple[bool, list[UUID]]:
        """Atomically release any reserved active-run quota and delete the conversation.

        Preserves canonical lock order:
        ai_conversations -> ai_turns -> ai_quota_reservations -> ai_user_quotas.
        """
        now = datetime.now(UTC)
        with self._sessions.begin() as session:
            is_pg = (
                session.get_bind() is not None
                and session.get_bind().dialect.name == "postgresql"
            )
            conv_q = select(ConversationRow).where(
                ConversationRow.id == str(conversation_id),
                ConversationRow.owner_id == owner_id,
            )
            if is_pg:
                conv_q = conv_q.with_for_update()
            conv = session.scalar(conv_q)
            if conv is None:
                return False, []
            conv_id = conv.id

            turns_q = select(TurnRow).where(TurnRow.conversation_id == conv_id)
            if is_pg:
                turns_q = turns_q.with_for_update()
            turns = list(session.scalars(turns_q).all())
            turn_ids = [t.id for t in turns]
            active_run_ids = [
                UUID(t.id) for t in turns if t.status in ACTIVE_RUN_STATUSES
            ]

            if turn_ids:
                turns_by_id = {t.id: t for t in turns}
                res_q = select(QuotaReservationRow).where(
                    QuotaReservationRow.run_id.in_(turn_ids),
                    QuotaReservationRow.status == "RESERVED",
                )
                if is_pg:
                    res_q = res_q.with_for_update()
                reserved_rows = list(session.scalars(res_q).all())
                for reservation in reserved_rows:
                    turn = turns_by_id.get(reservation.run_id)
                    was_never_started = turn is not None and turn.started_at is None
                    turn_usage = (
                        turn.usage
                        if turn is not None and isinstance(turn.usage, dict)
                        else {}
                    )
                    _settle_locked_reservation(
                        session,
                        reservation=reservation,
                        usage=turn_usage,
                        usage_status="KNOWN" if was_never_started else "ESTIMATED",
                        released=was_never_started,
                        now=now,
                    )
                session.execute(
                    delete(QuotaReservationRow).where(
                        QuotaReservationRow.run_id.in_(turn_ids)
                    )
                )
                session.execute(
                    delete(RunOutboxRow).where(RunOutboxRow.run_id.in_(turn_ids))
                )
                session.execute(
                    delete(TurnRow).where(TurnRow.conversation_id == conv_id)
                )
            session.execute(
                delete(ConversationRow).where(
                    ConversationRow.id == conv_id,
                    ConversationRow.owner_id == owner_id,
                )
            )
            return True, active_run_ids

    def delete_conversation(self, owner_id: str, conversation_id: UUID) -> bool:
        deleted, _ = self.delete_conversation_with_active_runs(
            owner_id, conversation_id
        )
        return deleted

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


def _auto_title(prompt: str, limit: int = 60) -> str:
    cleaned = " ".join(prompt.strip().split())
    if len(cleaned) <= limit:
        return cleaned
    cutoff = limit - 1
    split_at = cleaned.rfind(" ", 0, cutoff)
    if split_at >= limit // 2:
        return cleaned[:split_at].rstrip() + "…"
    return cleaned[:cutoff] + "…"
