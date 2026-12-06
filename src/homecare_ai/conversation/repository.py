"""Owner-scoped, optimistic conversation storage for a supplied SQLAlchemy session factory."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    select,
    update,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class ConversationRow(Base):
    __tablename__ = "ai_conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(200), index=True)
    condition: Mapped[str] = mapped_column(String(1))
    version: Mapped[int] = mapped_column(Integer, default=0)
    busy: Mapped[bool] = mapped_column(Boolean, default=False)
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
    message_id: Mapped[str] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer)
    prompt: Mapped[str] = mapped_column(String(4000))
    reply: Mapped[str | None] = mapped_column(String(12000), nullable=True)
    usage: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    message_history: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, nullable=True
    )
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClaimStatus(StrEnum):
    CLAIMED = "CLAIMED"
    REPLAY = "REPLAY"
    CONFLICT = "CONFLICT"
    INACCESSIBLE = "INACCESSIBLE"


class ConversationStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def create(self, owner_id: str, condition: str) -> ConversationRow:
        if not owner_id.strip() or condition not in {"B", "C", "D"}:
            raise ValueError("invalid conversation owner or condition")
        now = datetime.now(UTC)
        row = ConversationRow(
            id=str(uuid4()),
            owner_id=owner_id,
            condition=condition,
            version=0,
            busy=False,
            created_at=now,
            updated_at=now,
        )
        with self._sessions.begin() as session:
            session.add(row)
            session.flush()
            session.expunge(row)
        return row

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

    def claim(
        self,
        owner_id: str,
        conversation_id: UUID,
        message_id: UUID,
        expected_version: int,
        prompt: str,
    ) -> tuple[ClaimStatus, TurnRow | None]:
        if not 0 <= expected_version or not 1 <= len(prompt.strip()) <= 4000:
            return ClaimStatus.CONFLICT, None
        conversation_key = str(conversation_id)
        message_key = str(message_id)
        with self._sessions.begin() as session:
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
                if replay.prompt != prompt:
                    return ClaimStatus.CONFLICT, None
                session.expunge(replay)
                return ClaimStatus.REPLAY, replay
            if conversation.busy or conversation.version != expected_version:
                return ClaimStatus.CONFLICT, None
            next_version = expected_version + 1
            claimed_id = session.scalar(
                update(ConversationRow)
                .where(
                    ConversationRow.id == conversation_key,
                    ConversationRow.owner_id == owner_id,
                    ConversationRow.version == expected_version,
                    ConversationRow.busy.is_(False),
                )
                .values(
                    version=next_version,
                    busy=True,
                    updated_at=datetime.now(UTC),
                )
                .returning(ConversationRow.id)
            )
            if claimed_id is None:
                return ClaimStatus.CONFLICT, None
            turn = TurnRow(
                id=str(uuid4()),
                conversation_id=conversation_key,
                message_id=message_key,
                version=next_version,
                prompt=prompt,
                status="RUNNING",
                usage={},
                created_at=datetime.now(UTC),
            )
            session.add(turn)
            session.flush()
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
            released_id = session.scalar(
                update(ConversationRow)
                .where(
                    ConversationRow.id == conversation_key,
                    ConversationRow.owner_id == owner_id,
                    ConversationRow.version == turn.version,
                    ConversationRow.busy.is_(True),
                )
                .values(busy=False, updated_at=datetime.now(UTC))
                .returning(ConversationRow.id)
            )
            if released_id is None:
                return False
            turn.reply = reply[:12000]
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
                if row.message_history:
                    messages.extend(row.message_history)
            return messages
