"""Persisted conversation orchestration; caller supplies verified owner scope."""

import asyncio
import base64
import binascii
import hashlib
import io
import warnings
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from PIL import Image, ImageOps, UnidentifiedImageError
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
    build_quick_replies_block,
    build_saved_address_blocks,
    build_ui_blocks,
)
from homecare_ai.agents.runtime import (
    ARCHITECTURE_ID,
    TurnResult,
    build_agent,
    classify_policy_refusal,
    compact_history_messages,
    run_turn,
)
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.config import Settings
from homecare_ai.conversation.repository import (
    RESERVED_TOKENS_PER_ACTIVE_RUN,
    ClaimStatus,
    ConversationRow,
    ConversationStore,
    QuotaExceededError,
    TurnRow,
    bound_reply,
    turn_fingerprint,
)
from homecare_ai.conversation.schemas import (
    ConversationMessagesView,
    ConversationUpdateInput,
    ConversationView,
    MessageTurnView,
    StudyTelemetryAck,
    StudyTelemetryEventInput,
    TurnAttachment,
    TurnInput,
    TurnView,
    UiBlock,
)
from homecare_ai.stream import RunHandoff, RunHandoffStore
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
        self,
        settings: Settings,
        model: Model,
        store: ConversationStore,
        *,
        handoff_store: RunHandoffStore | None = None,
    ) -> None:
        self._settings = settings
        self._model = model
        self._store = store
        self._handoff_store = handoff_store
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
        self, owner_id: str, limit: int = 20, *, q: str | None = None
    ) -> list[ConversationView]:
        rows = await asyncio.to_thread(self._store.list_by_owner, owner_id, limit, q=q)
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

    async def update_conversation(
        self,
        owner_id: str,
        conversation_id: UUID,
        patch: ConversationUpdateInput,
    ) -> ConversationView | None:
        fields = patch.model_fields_set
        row = await asyncio.to_thread(
            self._store.update_conversation,
            owner_id,
            conversation_id,
            title=patch.title,
            update_title="title" in fields,
            pinned=patch.pinned if "pinned" in fields else None,
        )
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

    async def delete_conversation_with_active_runs(
        self, owner_id: str, conversation_id: UUID
    ) -> tuple[bool, list[UUID]]:
        return await asyncio.to_thread(
            self._store.delete_conversation_with_active_runs,
            owner_id,
            conversation_id,
        )

    async def delete_conversation(self, owner_id: str, conversation_id: UUID) -> bool:
        deleted, _ = await self.delete_conversation_with_active_runs(
            owner_id, conversation_id
        )
        return deleted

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

    async def check_quota(self, owner_id: str) -> tuple[bool, str | None]:
        return await asyncio.to_thread(
            self._store.check_user_quota,
            owner_id,
            daily_token_limit=self._settings.ai_user_daily_token_limit,
            max_concurrent_runs=self._settings.ai_user_max_concurrent_runs,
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
        *,
        access_token: str | None = None,
        correlation_id: str | None = None,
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
        is_policy_refused = classify_policy_refusal(prompt) is not None
        reads.refs.load_snapshot(conversation.issued_refs)
        model_prompt = _validate_and_format_turn(turn, prompt, reads, owner_id)
        if (
            not is_policy_refused
            and len(turn.attachments) > self._settings.ai_max_images_per_turn
        ):
            raise ValueError(
                f"Tối đa {self._settings.ai_max_images_per_turn} ảnh cho mỗi lượt tư vấn."
            )
        attachment_media_ids = (
            ()
            if is_policy_refused
            else tuple(
                a.media_id.strip()
                for a in turn.attachments
                if a.media_id and a.media_id.strip()
            )
        )
        image_content = None if is_policy_refused else _decode_image_attachment(turn)
        fp = _fingerprint(turn, prompt, image_content)
        reserved_tokens = min(
            RESERVED_TOKENS_PER_ACTIVE_RUN, self._settings.agent_total_token_limit
        )

        # Fast async path (< 1s): store encrypted ephemeral auth + media IDs (not raw bytes when
        # media-service attachments exist) in Redis so the worker fetches & passes list[BinaryContent].
        if self._handoff_store is not None and access_token:
            handoff_id = uuid4()
            await self._handoff_store.put(
                handoff_id,
                RunHandoff(
                    access_token=access_token,
                    image_content=None if attachment_media_ids else image_content,
                    attachment_media_ids=attachment_media_ids,
                    actor_email=reads.actor_email,
                    actor_phone=reads.actor_phone,
                ),
            )
            confirmed = (
                {
                    "province_code": reads.confirmed_area.province_code,
                    "ward_code": reads.confirmed_area.ward_code,
                }
                if reads.confirmed_area is not None
                else None
            )
            pending_prepared: dict[str, Any] = {
                "pending": True,
                "handoff_id": str(handoff_id),
                "owner_id": owner_id,
                "conversation_id": str(conversation_id),
                "model_prompt": model_prompt,
                "confirmed_area": confirmed,
                "has_image": bool(attachment_media_ids or image_content is not None),
                "correlation_id": correlation_id,
            }
            try:
                status, row = await asyncio.to_thread(
                    self._store.enqueue_run,
                    owner_id,
                    conversation_id,
                    turn,
                    pending_prepared,
                    fingerprint=fp,
                    daily_token_limit=self._settings.ai_user_daily_token_limit,
                    max_concurrent_runs=self._settings.ai_user_max_concurrent_runs,
                    reserved_tokens_per_run=reserved_tokens,
                )
            except Exception:
                await self._handoff_store.delete(handoff_id)
                raise
            if status is ClaimStatus.REPLAY and row is not None:
                await self._handoff_store.delete(handoff_id)
                return _to_turn_view(row, replayed=True)
            if status is ClaimStatus.INACCESSIBLE:
                await self._handoff_store.delete(handoff_id)
                raise LookupError("conversation is inaccessible")
            if status is ClaimStatus.RATE_LIMITED:
                await self._handoff_store.delete(handoff_id)
                raise QuotaExceededError(
                    "Bạn đã đạt hạn mức lượt chạy đồng thời hoặc token trong ngày. Vui lòng thử lại sau."
                )
            if status is not ClaimStatus.CLAIMED or row is None:
                await self._handoff_store.delete(handoff_id)
                raise RuntimeError(status.value)
            return _to_turn_view(row)

        # Enforce quota BEFORE running the model on the non-handoff sync fallback path so
        # over-quota users never trigger LLM token spend (atomic claim also re-checks below).
        allowed, quota_reason = await asyncio.to_thread(
            self._store.check_user_quota,
            owner_id,
            daily_token_limit=self._settings.ai_user_daily_token_limit,
            max_concurrent_runs=self._settings.ai_user_max_concurrent_runs,
            reserved_tokens_per_run=reserved_tokens,
        )
        if not allowed:
            raise QuotaExceededError(
                quota_reason
                or "Bạn đã đạt hạn mức lượt chạy đồng thời hoặc token trong ngày. Vui lòng thử lại sau."
            )
        history = await asyncio.to_thread(
            self._store.history, owner_id, conversation_id, 8
        )
        # Per-turn budget: do not starve multi-turn conversations across prior turns.
        reads.prior_usage = {}
        reads.conversation_id = str(conversation_id)
        reads.run_id = str(turn.message_id)
        result = await run_turn(
            self._settings,
            self._model,
            reads,
            model_prompt,
            ModelMessagesTypeAdapter.validate_python(
                compact_history_messages(history or [])
            ),
            agent=self._get_agent(),
            prior_usage={},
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
            self._store.enqueue_run,
            owner_id,
            conversation_id,
            turn,
            prepared,
            fingerprint=fp,
            daily_token_limit=self._settings.ai_user_daily_token_limit,
            max_concurrent_runs=self._settings.ai_user_max_concurrent_runs,
            reserved_tokens_per_run=reserved_tokens,
        )
        if status is ClaimStatus.REPLAY and row is not None:
            return _to_turn_view(row, replayed=True)
        if status is ClaimStatus.INACCESSIBLE:
            raise LookupError("conversation is inaccessible")
        if status is ClaimStatus.RATE_LIMITED:
            raise QuotaExceededError(
                "Bạn đã đạt hạn mức lượt chạy đồng thời hoặc token trong ngày. Vui lòng thử lại sau."
            )
        if status is not ClaimStatus.CLAIMED or row is None:
            raise RuntimeError(status.value)
        return _to_turn_view(row)

    async def preflight(
        self, owner_id: str, conversation_id: UUID, turn: TurnInput
    ) -> TurnView | None:
        if not isinstance(turn.message, str) or not turn.message.strip():
            raise ValueError("message is required")
        prompt = turn.message.strip()
        is_policy_refused = classify_policy_refusal(prompt) is not None
        image_content = None if is_policy_refused else _decode_image_attachment(turn)
        fp = _fingerprint(turn, prompt, image_content)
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
            retry_failed=turn.retry_failed,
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
        is_policy_refused = classify_policy_refusal(prompt) is not None
        image_content = None if is_policy_refused else _decode_image_attachment(turn)
        reads.refs.load_snapshot(conversation.issued_refs)
        model_prompt = _validate_and_format_turn(turn, prompt, reads, owner_id)
        fp = _fingerprint(turn, prompt, image_content)
        lease_seconds = max(60, int(self._settings.agent_run_timeout_seconds) + 30)
        reserved_tokens = min(
            RESERVED_TOKENS_PER_ACTIVE_RUN, self._settings.agent_total_token_limit
        )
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
            retry_failed=turn.retry_failed,
            daily_token_limit=self._settings.ai_user_daily_token_limit,
            max_concurrent_runs=self._settings.ai_user_max_concurrent_runs,
            reserved_tokens_per_run=reserved_tokens,
        )
        if status is ClaimStatus.REPLAY and claimed is not None:
            return _to_turn_view(claimed, replayed=True)
        if status is ClaimStatus.INACCESSIBLE:
            raise LookupError("conversation is inaccessible")
        if status is ClaimStatus.RATE_LIMITED:
            raise QuotaExceededError(
                "Bạn đã đạt hạn mức lượt chạy đồng thời hoặc token trong ngày. Vui lòng thử lại sau."
            )
        if status is not ClaimStatus.CLAIMED:
            raise RuntimeError(status.value)
        assert claimed is not None
        # Enforce quota BEFORE running the model on the non-handoff sync fallback path so
        # over-quota users never trigger LLM token spend (atomic claim also re-checks below).
        allowed, quota_reason = await asyncio.to_thread(
            self._store.check_user_quota,
            owner_id,
            daily_token_limit=self._settings.ai_user_daily_token_limit,
            max_concurrent_runs=self._settings.ai_user_max_concurrent_runs,
            reserved_tokens_per_run=reserved_tokens,
        )
        if not allowed:
            raise QuotaExceededError(
                quota_reason
                or "Bạn đã đạt hạn mức lượt chạy đồng thời hoặc token trong ngày. Vui lòng thử lại sau."
            )
        history = await asyncio.to_thread(
            self._store.history, owner_id, conversation_id, 8
        )
        # Per-turn budget: do not starve multi-turn conversations across prior turns.
        reads.prior_usage = {}
        reads.conversation_id = str(conversation_id)
        reads.run_id = str(claimed.id)
        try:
            result: TurnResult = await run_turn(
                self._settings,
                self._model,
                reads,
                model_prompt,
                ModelMessagesTypeAdapter.validate_python(
                    compact_history_messages(history or [])
                ),
                agent=self._get_agent(),
                prior_usage={},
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
    is_safety_escalation = result.reply.kind == "safety_escalation"
    if is_safety_escalation:
        # Suppress routine maintenance/action cards that could contradict a hazard warning.
        ui_blocks = [
            b for b in ui_blocks if b.get("type") in {"service_card", "diagnostic_card"}
        ]
    if result.plan is not None and result.plan.diagnostic_assessment is not None:
        diag_block = build_diagnostic_block(
            result.plan.diagnostic_assessment,
            force_hazard=is_safety_escalation,
            verified_web_sources=reads.web_sources,
            actor_id=owner_id,
            run_id=reads.run_id,
            conversation_id=reads.conversation_id,
        )
        if diag_block is not None:
            ui_blocks.insert(0, diag_block)
    if (
        not is_safety_escalation
        and result.plan is not None
        and result.plan.proposed_action is not None
    ):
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
    from homecare_ai.presentation.card_builders import enrich_ui_blocks

    ui_blocks = enrich_ui_blocks(ui_blocks)
    quick = build_quick_replies_block(
        reply_kind=result.reply.kind,
        requested_fields=list(result.reply.requested_fields),
        ui_blocks=ui_blocks,
        subject_scope=result.plan.subject_scope if result.plan is not None else None,
    )
    if quick is not None:
        ui_blocks.append(quick)
    return ui_blocks


def _fingerprint(
    turn: TurnInput,
    prompt: str,
    image_content: tuple[bytes, str] | None = None,
) -> str:
    image_sha256 = (
        hashlib.sha256(image_content[0]).hexdigest()
        if image_content is not None
        else None
    )
    image_mime_type = image_content[1] if image_content is not None else None
    return turn_fingerprint(
        prompt,
        turn.address_id,
        turn_type=turn.turn_type,
        selection_kind=turn.selection_kind,
        selected_ref=turn.selected_ref,
        control_action=turn.control_action,
        image_sha256=image_sha256,
        image_mime_type=image_mime_type,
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
    if turn.selection_kind == "device":
        return (
            f"{prompt} [selected:device={turn.selected_ref}] "
            "(Người dùng vừa chọn thiết bị này để tiếp tục yêu cầu trước đó. "
            "Hãy gọi ngay tool/chuyên gia phù hợp với ref thiết bị này — ví dụ "
            "delegate_maintenance nếu đang hỏi lịch bảo dưỡng/bảo trì, hoặc "
            "check_warranty / get_device_detail / delegate_diagnostic — trước khi trả ReplyPlan.)"
        )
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
    from homecare_ai.presentation.composer import compose_lead_text

    raw_blocks = meta.get("ui_blocks")
    ui_blocks = _parse_ui_blocks(raw_blocks)
    lead_text = compose_lead_text(
        row.reply,
        raw_blocks if isinstance(raw_blocks, list) else [],
        reply_kind=reply_kind,
    )
    return TurnView(
        run_id=UUID(row.id),
        message_id=UUID(row.message_id),
        version=row.version,
        reply=row.reply,
        lead_text=lead_text,
        reply_kind=reply_kind,
        requested_fields=requested_fields,
        evidence_refs=evidence_refs,
        ui_blocks=ui_blocks,
        usage=_usage(row.usage),
        status=cast(
            Literal[
                "QUEUED",
                "RUNNING",
                "STREAMING",
                "COMPLETED",
                "FAILED",
                "CANCELLED",
                "TIMED_OUT",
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
    from homecare_ai.presentation.composer import compose_lead_text

    raw_blocks = meta.get("ui_blocks")
    ui_blocks = _parse_ui_blocks(raw_blocks)
    lead_text = compose_lead_text(
        row.reply,
        raw_blocks if isinstance(raw_blocks, list) else [],
        reply_kind=reply_kind,
    )
    return MessageTurnView(
        run_id=UUID(row.id),
        message_id=UUID(row.message_id),
        version=row.version,
        prompt=row.prompt,
        attachments=_parse_attachments(row.attachments),
        reply=row.reply,
        lead_text=lead_text,
        reply_kind=reply_kind,
        requested_fields=requested_fields,
        ui_blocks=ui_blocks,
        status=cast(
            Literal[
                "QUEUED",
                "RUNNING",
                "STREAMING",
                "COMPLETED",
                "FAILED",
                "CANCELLED",
                "TIMED_OUT",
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


def _parse_attachments(raw: Any) -> list[TurnAttachment]:
    if not isinstance(raw, list):
        return []
    parsed: list[TurnAttachment] = []
    for item in raw:
        if isinstance(item, TurnAttachment):
            parsed.append(item)
        elif isinstance(item, dict):
            try:
                parsed.append(TurnAttachment.model_validate(item))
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
        title=row.title,
        pinned=bool(row.pinned),
        preview=preview,
        active_run_id=active_run_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_MAX_IMAGE_DIM = 8192
_MAX_IMAGE_PIXELS = 25_000_000
_IMAGE_MAGIC: dict[str, tuple[bytes, ...]] = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
}
_PIL_FORMAT_TO_MIME: dict[str, str] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def sanitize_and_decode_image(
    raw: bytes,
    mime: str,
    *,
    max_bytes: int = _MAX_IMAGE_BYTES,
    max_dim: int = _MAX_IMAGE_DIM,
    max_pixels: int = _MAX_IMAGE_PIXELS,
) -> tuple[bytes, str]:
    """Fully decode, validate format/bounds, apply EXIF orientation, and re-encode fresh pixels.

    Strips all JPEG/PNG/WebP metadata (EXIF/GPS/XMP/IPTC/COM/tEXt/iTXt/eXIf) by rebuilding
    the image strictly from decoded pixel bytes.
    """
    normalized_mime = mime.split(";", 1)[0].strip().lower()
    if normalized_mime not in _IMAGE_MAGIC:
        raise ValueError("image_mime_type must be image/jpeg, image/png, or image/webp")
    if not raw or len(raw) > max_bytes:
        raise ValueError(
            f"image attachment exceeds {max_bytes // (1024 * 1024)} MB limit"
        )
    if not any(raw.startswith(sig) for sig in _IMAGE_MAGIC[normalized_mime]):
        raise ValueError("image bytes do not match declared MIME type")
    if normalized_mime == "image/webp" and (len(raw) < 12 or raw[8:12] != b"WEBP"):
        raise ValueError("image bytes do not match declared MIME type")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as img:
                pil_format = (img.format or "").upper()
                detected_mime = _PIL_FORMAT_TO_MIME.get(pil_format)
                if detected_mime != normalized_mime:
                    raise ValueError("image format does not match declared MIME type")
                width, height = img.size
                if width < 1 or height < 1 or width > max_dim or height > max_dim:
                    raise ValueError(
                        f"image dimensions must be between 1 and {max_dim}px"
                    )
                if width * height > max_pixels:
                    raise ValueError("image exceeds maximum pixel count")
                img.load()
                transposed = ImageOps.exif_transpose(img)
                target_mode = transposed.mode
                if pil_format == "JPEG" and target_mode not in {"RGB", "L"}:
                    transposed = transposed.convert("RGB")
                elif (
                    pil_format == "PNG"
                    and target_mode not in {"RGB", "RGBA", "L", "LA"}
                ) or (pil_format == "WEBP" and target_mode not in {"RGB", "RGBA"}):
                    needs_alpha = (
                        "A" in target_mode or "transparency" in transposed.info
                    )
                    transposed = transposed.convert("RGBA" if needs_alpha else "RGB")
                clean = Image.frombytes(
                    transposed.mode, transposed.size, transposed.tobytes()
                )
                buf = io.BytesIO()
                if pil_format == "JPEG":
                    clean.save(buf, format="JPEG", quality=92, optimize=False)
                elif pil_format == "PNG":
                    clean.save(buf, format="PNG")
                else:
                    clean.save(buf, format="WEBP", quality=90)
                return buf.getvalue(), normalized_mime
    except ValueError:
        raise
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
    ) as exc:
        raise ValueError("invalid or corrupt image attachment") from exc


def _decode_image_attachment(turn: TurnInput) -> tuple[bytes, str] | None:
    if not turn.image_base64:
        return None
    mime = turn.image_mime_type or ""
    if mime not in _IMAGE_MAGIC:
        raise ValueError("image_mime_type must be image/jpeg, image/png, or image/webp")
    try:
        raw = base64.b64decode(turn.image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("invalid base64 image attachment") from exc
    return sanitize_and_decode_image(raw, mime)


def _usage(value: dict[str, Any]) -> dict[str, int | float | str]:
    return {
        key: item
        for key, item in value.items()
        if isinstance(item, (int, float, str)) and not isinstance(item, bool)
    }
