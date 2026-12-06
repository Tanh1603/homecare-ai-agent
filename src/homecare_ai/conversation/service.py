"""Persisted conversation orchestration; caller supplies verified owner scope."""

import asyncio
from typing import Any, Literal, cast
from uuid import UUID

from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.models import Model

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.outputs import Mode, Reply
from homecare_ai.agents.runtime import TurnResult, run_turn
from homecare_ai.config import Settings
from homecare_ai.conversation.repository import ClaimStatus, ConversationStore
from homecare_ai.conversation.schemas import (
    Condition,
    ConversationView,
    TurnInput,
    TurnView,
)


class ConversationService:
    def __init__(
        self, settings: Settings, model: Model, store: ConversationStore
    ) -> None:
        self._settings = settings
        self._model = model
        self._store = store

    async def create(self, owner_id: str, condition: Condition) -> ConversationView:
        row = await asyncio.to_thread(self._store.create, owner_id, condition)
        return ConversationView(
            id=UUID(row.id), condition=condition, version=row.version, busy=row.busy
        )

    async def process_turn(
        self,
        owner_id: str,
        conversation_id: UUID,
        turn: TurnInput,
        reads: HomeCareContext,
    ) -> TurnView:
        conversation = await asyncio.to_thread(
            self._store.get, owner_id, conversation_id
        )
        if conversation is None:
            raise LookupError("conversation is inaccessible")
        if not isinstance(turn.message, str) or not turn.message.strip():
            raise ValueError("message is required")
        history = await asyncio.to_thread(
            self._store.history, owner_id, conversation_id, 8
        )
        status, claimed = await asyncio.to_thread(
            self._store.claim,
            owner_id,
            conversation_id,
            turn.message_id,
            turn.expected_version,
            turn.message.strip(),
        )
        if status is ClaimStatus.REPLAY and claimed is not None:
            replay_status = cast(
                Literal["RUNNING", "COMPLETED", "FAILED"], claimed.status
            )
            return TurnView(
                message_id=UUID(claimed.message_id),
                version=claimed.version,
                reply=claimed.reply,
                usage=_usage(claimed.usage),
                status=replay_status,
            )
        if status is not ClaimStatus.CLAIMED:
            raise RuntimeError(status.value)
        assert claimed is not None
        if conversation.condition not in ("B", "C", "D"):
            raise RuntimeError("stored conversation condition is invalid")
        try:
            result: TurnResult = await run_turn(
                self._settings,
                self._model,
                cast(Mode, conversation.condition),
                reads,
                turn.message.strip(),
                ModelMessagesTypeAdapter.validate_python(history or []),
            )
        except Exception:  # noqa: BLE001 - release the persisted claim on any agent crash
            # Always release the optimistic claim on unexpected agent failures.
            result = TurnResult(
                reply=Reply(
                    kind="unavailable",
                    text="Chưa thể hoàn thành lượt xử lý. Vui lòng thử lại sau.",
                ),
                usage={},
                failed=True,
                message_history=None,
            )
        saved = await asyncio.to_thread(
            self._store.finish,
            owner_id,
            conversation_id,
            turn.message_id,
            result.reply.text,
            result.usage,
            result.failed,
            result.message_history,
        )
        if not saved:
            raise RuntimeError("turn result could not be persisted")
        return TurnView(
            message_id=turn.message_id,
            version=claimed.version,
            reply=result.reply.text,
            usage=_usage(result.usage),
            status="FAILED" if result.failed else "COMPLETED",
        )


def _usage(value: dict[str, Any]) -> dict[str, int | str]:
    return {
        key: item
        for key, item in value.items()
        if isinstance(item, (int, str)) and not isinstance(item, bool)
    }
