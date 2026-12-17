"""Persisted conversation orchestration; caller supplies verified owner scope."""

import asyncio
import base64
import binascii
from typing import Any, Literal, cast
from uuid import UUID

from pydantic import ValidationError
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.models import Model

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.outputs import (
    Reply,
    ReplyPlan,
    build_diagnostic_block,
    build_maintenance_action_block,
    build_saved_address_blocks,
    build_ui_blocks,
)
from homecare_ai.agents.runtime import (
    ARCHITECTURE_ID,
    TurnResult,
    build_agent,
    run_turn,
)
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.config import Settings
from homecare_ai.conversation.repository import (
    ClaimStatus,
    ConversationRow,
    ConversationStore,
    TurnRow,
    bound_reply,
    turn_fingerprint,
)
from homecare_ai.conversation.schemas import (
    ConversationMessagesView,
    ConversationView,
    MessageTurnView,
    StudyTelemetryAck,
    StudyTelemetryEventInput,
    TurnInput,
    TurnView,
    UiBlock,
)
from homecare_ai.tools.references import ResourceType

_SELECTION_TYPES = {
    "device": ResourceType.DEVICE,
    "service": ResourceType.OFFERING,
    "provider": ResourceType.PROVIDER,
}


class PreparationUnavailable(Exception):
    """Authenticated evidence planning failed before a run was accepted."""


class ConversationService:
    def __init__(
        self, settings: Settings, model: Model, store: ConversationStore
    ) -> None:
        self._settings = settings
        self._model = model
        self._store = store
        self._agent: Agent[HomeCareContext, ReplyPlan] | None = None

    def _get_agent(self) -> Agent[HomeCareContext, ReplyPlan]:
        if self._agent is None:
            self._agent = build_agent(self._settings, self._model)
        return self._agent

    async def create(self, owner_id: str) -> ConversationView:
        row = await asyncio.to_thread(self._store.create, owner_id)
        return _to_conversation_view(row)

    async def record_study_events(
        self, owner_id: str, events: list[StudyTelemetryEventInput]
    ) -> StudyTelemetryAck:
        accepted = await asyncio.to_thread(
            self._store.record_study_events, owner_id, events
        )
        return StudyTelemetryAck(accepted=accepted)

    async def list_conversations(
        self, owner_id: str, limit: int = 20
    ) -> list[ConversationView]:
        rows = await asyncio.to_thread(self._store.list_by_owner, owner_id, limit)
        ids = [row.id for row in rows]
        previews, active_runs = await asyncio.to_thread(
            self._store.conversation_metadata, owner_id, ids
        )
        return [
            _to_conversation_view(
                row,
                preview=previews.get(row.id),
                active_run_id=active_runs.get(row.id),
            )
            for row in rows
        ]

    async def get_conversation(
        self, owner_id: str, conversation_id: UUID
    ) -> ConversationView | None:
        row = await asyncio.to_thread(self._store.get, owner_id, conversation_id)
        if row is None:
            return None
        previews, active_runs = await asyncio.to_thread(
            self._store.conversation_metadata, owner_id, [row.id]
        )
        return _to_conversation_view(
            row,
            preview=previews.get(row.id),
            active_run_id=active_runs.get(row.id),
        )

    async def list_messages(
        self,
        owner_id: str,
        conversation_id: UUID,
        *,
        limit: int = 50,
        before_version: int | None = None,
    ) -> ConversationMessagesView | None:
        conversation, rows, has_more, active_run_id = await asyncio.to_thread(
            self._store.list_turns,
            owner_id,
            conversation_id,
            limit=limit,
            before_version=before_version,
        )
        if conversation is None:
            return None
        return ConversationMessagesView(
            conversation_id=UUID(conversation.id),
            version=conversation.version,
            busy=conversation.busy,
            active_run_id=active_run_id,
            items=[_to_message_turn_view(row) for row in rows],
            has_more=has_more,
        )

    async def get_run(
        self, owner_id: str, conversation_id: UUID, run_id: UUID
    ) -> TurnView | None:
        row = await asyncio.to_thread(
            self._store.get_turn, owner_id, conversation_id, run_id
        )
        return None if row is None else _to_turn_view(row)

    async def cancel_run(
        self, owner_id: str, conversation_id: UUID, run_id: UUID
    ) -> TurnView | None:
        row = await asyncio.to_thread(
            self._store.cancel_run, owner_id, conversation_id, run_id
        )
        return None if row is None else _to_turn_view(row)

    async def enqueue_turn(
        self,
        owner_id: str,
        conversation_id: UUID,
        turn: TurnInput,
        reads: HomeCareContext,
    ) -> TurnView:
        replay = await self.preflight(owner_id, conversation_id, turn)
        if replay is not None:
            return replay
        conversation = await asyncio.to_thread(
            self._store.get, owner_id, conversation_id
        )
        if conversation is None:
            raise LookupError("conversation is inaccessible")
        prompt = turn.message.strip()
        reads.refs.load_snapshot(conversation.issued_refs)
        model_prompt = _validate_and_format_turn(turn, prompt, reads, owner_id)
        history = await asyncio.to_thread(
            self._store.history, owner_id, conversation_id, 8
        )
        prior_usage = await asyncio.to_thread(
            self._store.sum_usage,
            owner_id,
            conversation_id,
            conversation.active_task_id,
        )
        reads.prior_usage = dict(prior_usage)
        image_content = _decode_image_attachment(turn)
        result = await run_turn(
            self._settings,
            self._model,
            reads,
            model_prompt,
            ModelMessagesTypeAdapter.validate_python(history or []),
            agent=self._get_agent(),
            prior_usage=prior_usage,
            image_content=image_content,
        )
        if result.failed or result.plan is None:
            raise PreparationUnavailable("AI preparation unavailable")
        ui_blocks = await _build_turn_ui_blocks(result, reads, owner_id)
        prepared = {
            "source_text": bound_reply(result.reply.text),
            "reply_kind": result.reply.kind,
            "requested_fields": list(result.reply.requested_fields),
            "evidence_refs": list(result.reply.evidence_refs),
            "ui_blocks": ui_blocks,
            "usage": result.usage,
            "message_history": result.message_history,
            "issued_refs": reads.refs.export(),
        }
        status, row = await asyncio.to_thread(
            self._store.enqueue_run, owner_id, conversation_id, turn, prepared
        )
        if status is ClaimStatus.REPLAY and row is not None:
            return _to_turn_view(row, replayed=True)
        if status is ClaimStatus.INACCESSIBLE:
            raise LookupError("conversation is inaccessible")
        if status is not ClaimStatus.CLAIMED or row is None:
            raise RuntimeError(status.value)
        return _to_turn_view(row)

    async def preflight(
        self, owner_id: str, conversation_id: UUID, turn: TurnInput
    ) -> TurnView | None:
        if not isinstance(turn.message, str) or not turn.message.strip():
            raise ValueError("message is required")
        prompt = turn.message.strip()
        fp = _fingerprint(turn, prompt)
        status, replay = await asyncio.to_thread(
            self._store.preflight,
            owner_id,
            conversation_id,
            turn.message_id,
            turn.expected_version,
            prompt,
            turn.address_id,
            fingerprint=fp,
            new_task=turn.new_task,
        )
        if status is ClaimStatus.REPLAY and replay is not None:
            return _to_turn_view(replay, replayed=True)
        if status is ClaimStatus.INACCESSIBLE:
            raise LookupError("conversation is inaccessible")
        if status is not ClaimStatus.CLAIMED:
            raise RuntimeError(status.value)
        return None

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
        prompt = turn.message.strip()
        image_content = _decode_image_attachment(turn)
        reads.refs.load_snapshot(conversation.issued_refs)
        model_prompt = _validate_and_format_turn(turn, prompt, reads, owner_id)
        fp = _fingerprint(turn, prompt)
        lease_seconds = max(60, int(self._settings.agent_run_timeout_seconds) + 30)
        status, claimed = await asyncio.to_thread(
            self._store.claim,
            owner_id,
            conversation_id,
            turn.message_id,
            turn.expected_version,
            prompt,
            address_id=turn.address_id,
            fingerprint=fp,
            lease_seconds=lease_seconds,
            new_task=turn.new_task,
        )
        if status is ClaimStatus.REPLAY and claimed is not None:
            return _to_turn_view(claimed, replayed=True)
        if status is ClaimStatus.INACCESSIBLE:
            raise LookupError("conversation is inaccessible")
        if status is not ClaimStatus.CLAIMED:
            raise RuntimeError(status.value)
        assert claimed is not None
        history = await asyncio.to_thread(
            self._store.history, owner_id, conversation_id, 8
        )
        prior_usage = await asyncio.to_thread(
            self._store.sum_usage, owner_id, conversation_id, claimed.task_id
        )
        reads.prior_usage = dict(prior_usage)
        try:
            result: TurnResult = await run_turn(
                self._settings,
                self._model,
                reads,
                model_prompt,
                ModelMessagesTypeAdapter.validate_python(history or []),
                agent=self._get_agent(),
                prior_usage=prior_usage,
                image_content=image_content,
            )
        except Exception as exc:  # noqa: BLE001 - release claim and keep partial telemetry
            result = TurnResult(
                reply=Reply(
                    kind="unavailable",
                    text="Chưa thể hoàn thành lượt xử lý. Vui lòng thử lại sau.",
                ),
                usage={
                    "architecture": ARCHITECTURE_ID,
                    "http_reads": reads.calls,
                    "error_type": type(exc).__name__,
                },
                failed=True,
                message_history=None,
            )
        except BaseException:
            # Release busy lock cleanly on task cancellation/shutdown before propagating.
            await asyncio.shield(
                asyncio.to_thread(
                    self._store.finish,
                    owner_id,
                    conversation_id,
                    turn.message_id,
                    "Chưa thể hoàn thành lượt xử lý. Vui lòng thử lại sau.",
                    {
                        "architecture": ARCHITECTURE_ID,
                        "http_reads": reads.calls,
                        "error_type": "Cancelled",
                    },
                    True,
                    None,
                    {
                        "kind": "unavailable",
                        "requested_fields": [],
                        "evidence_refs": [],
                    },
                )
            )
            raise
        ui_blocks = await _build_turn_ui_blocks(result, reads, owner_id)
        reply_meta: dict[str, Any] = {
            "kind": result.reply.kind,
            "requested_fields": list(result.reply.requested_fields),
            "evidence_refs": list(result.reply.evidence_refs),
            "ui_blocks": ui_blocks,
        }
        bounded_reply = bound_reply(result.reply.text)
        saved = await asyncio.to_thread(
            self._store.finish,
            owner_id,
            conversation_id,
            turn.message_id,
            bounded_reply,
            result.usage,
            result.failed,
            result.message_history,
            reply_meta,
            reads.refs.export(),
        )
        if not saved:
            raise RuntimeError("turn result could not be persisted")
        return TurnView(
            run_id=UUID(claimed.id),
            message_id=turn.message_id,
            version=claimed.version,
            reply=bounded_reply,
            reply_kind=result.reply.kind,
            requested_fields=list(result.reply.requested_fields),
            evidence_refs=list(result.reply.evidence_refs),
            ui_blocks=_parse_ui_blocks(ui_blocks),
            usage=_usage(result.usage),
            status="FAILED" if result.failed else "COMPLETED",
        )


async def _build_turn_ui_blocks(
    result: TurnResult, reads: HomeCareContext, owner_id: str
) -> list[dict[str, Any]]:
    refs = list(result.reply.evidence_refs)
    ui_blocks = build_ui_blocks(
        refs,
        reads.evidence,
        reads.refs,
        owner_id,
    )
    if result.plan is not None and result.plan.diagnostic_assessment is not None:
        diag_block = build_diagnostic_block(result.plan.diagnostic_assessment)
        if diag_block is not None:
            ui_blocks.insert(0, diag_block)
    if result.plan is not None and result.plan.proposed_action is not None:
        action_block = build_maintenance_action_block(
            result.plan.proposed_action,
            refs,
            reads.evidence,
            reads.refs,
            owner_id,
            reply_kind=result.reply.kind,
            requested_fields=list(result.reply.requested_fields),
        )
        if action_block is not None:
            ui_blocks.insert(0, action_block)
    if not ui_blocks and "saved_address" in result.reply.requested_fields:
        listed = await reads.clients.household.list_addresses()
        if listed.status is ReadStatus.OK and listed.data:
            ui_blocks = build_saved_address_blocks(listed.data)
    return ui_blocks


def _fingerprint(turn: TurnInput, prompt: str) -> str:
    return turn_fingerprint(
        prompt,
        turn.address_id,
        turn_type=turn.turn_type,
        selection_kind=turn.selection_kind,
        selected_ref=turn.selected_ref,
        control_action=turn.control_action,
    )


def _validate_and_format_turn(
    turn: TurnInput, prompt: str, reads: HomeCareContext, owner_id: str
) -> str:
    if turn.turn_type == "text":
        return prompt
    if turn.turn_type == "control":
        if turn.control_action not in {"cancel", "edit"}:
            raise ValueError("control_action must be cancel or edit")
        return f"[control:{turn.control_action}] {prompt}"
    if turn.selection_kind is None:
        raise ValueError("selection_kind is required for selection turns")
    if turn.selection_kind == "no_device":
        return f"[selection:no_device] {prompt}"
    if turn.selection_kind == "saved_address":
        if turn.address_id is None:
            raise ValueError("address_id is required for saved_address selection")
        return "[selection:saved_address]"
    rtype = _SELECTION_TYPES[turn.selection_kind]
    if (
        not turn.selected_ref
        or reads.refs.resolve(turn.selected_ref, rtype, owner_id) is None
    ):
        raise ValueError("selected resource reference is invalid or expired")
    return f"{prompt} [selected:{turn.selection_kind}={turn.selected_ref}]"


def _to_turn_view(row: TurnRow, *, replayed: bool = False) -> TurnView:
    meta = row.reply_meta if isinstance(row.reply_meta, dict) else {}
    reply_kind = meta.get("kind") if isinstance(meta.get("kind"), str) else None
    raw_fields = meta.get("requested_fields")
    requested_fields = (
        [f for f in raw_fields if isinstance(f, str)]
        if isinstance(raw_fields, list)
        else []
    )
    raw_refs = meta.get("evidence_refs")
    evidence_refs = (
        [r for r in raw_refs if isinstance(r, str)]
        if isinstance(raw_refs, list)
        else []
    )
    ui_blocks = _parse_ui_blocks(meta.get("ui_blocks"))
    return TurnView(
        run_id=UUID(row.id),
        message_id=UUID(row.message_id),
        version=row.version,
        reply=row.reply,
        reply_kind=reply_kind,
        requested_fields=requested_fields,
        evidence_refs=evidence_refs,
        ui_blocks=ui_blocks,
        usage=_usage(row.usage),
        status=cast(
            Literal[
                "QUEUED", "RUNNING", "STREAMING", "COMPLETED", "FAILED", "CANCELLED"
            ],
            row.status,
        ),
        replayed=replayed,
    )


def _to_message_turn_view(row: TurnRow) -> MessageTurnView:
    meta = row.reply_meta if isinstance(row.reply_meta, dict) else {}
    reply_kind = meta.get("kind") if isinstance(meta.get("kind"), str) else None
    raw_fields = meta.get("requested_fields")
    requested_fields = (
        [f for f in raw_fields if isinstance(f, str)]
        if isinstance(raw_fields, list)
        else []
    )
    return MessageTurnView(
        run_id=UUID(row.id),
        message_id=UUID(row.message_id),
        version=row.version,
        prompt=row.prompt,
        reply=row.reply,
        reply_kind=reply_kind,
        requested_fields=requested_fields,
        ui_blocks=_parse_ui_blocks(meta.get("ui_blocks")),
        status=cast(
            Literal[
                "QUEUED", "RUNNING", "STREAMING", "COMPLETED", "FAILED", "CANCELLED"
            ],
            row.status,
        ),
        created_at=row.created_at,
        completed_at=row.completed_at,
    )


def _parse_ui_blocks(raw: Any) -> list[UiBlock]:
    if not isinstance(raw, list):
        return []
    parsed: list[UiBlock] = []
    for item in raw:
        if isinstance(item, UiBlock):
            parsed.append(item)
        elif isinstance(item, dict):
            try:
                parsed.append(UiBlock.model_validate(item))
            except ValidationError:
                pass
    return parsed


def _to_conversation_view(
    row: ConversationRow,
    *,
    preview: str | None = None,
    active_run_id: UUID | None = None,
) -> ConversationView:
    return ConversationView(
        id=UUID(row.id),
        version=row.version,
        busy=row.busy,
        preview=preview,
        active_run_id=active_run_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_IMAGE_MAGIC: dict[str, tuple[bytes, ...]] = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
}


def _decode_image_attachment(turn: TurnInput) -> tuple[bytes, str] | None:
    if not turn.image_base64:
        return None
    mime = turn.image_mime_type
    if mime not in _IMAGE_MAGIC:
        raise ValueError("image_mime_type must be image/jpeg, image/png, or image/webp")
    try:
        raw = base64.b64decode(turn.image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("invalid base64 image attachment") from exc
    if not raw or len(raw) > _MAX_IMAGE_BYTES:
        raise ValueError("image attachment exceeds 5 MB limit")
    if not any(raw.startswith(sig) for sig in _IMAGE_MAGIC[mime]):
        raise ValueError("image bytes do not match declared MIME type")
    if mime == "image/webp" and raw[8:12] != b"WEBP":
        raise ValueError("invalid webp image header")
    return raw, mime


def _usage(value: dict[str, Any]) -> dict[str, int | str]:
    return {
        key: item
        for key, item in value.items()
        if isinstance(item, (int, str)) and not isinstance(item, bool)
    }
