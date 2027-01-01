"""Background AI generation; the HTTP/SSE client never runs a model."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import aio_pika
import httpx
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.models import Model
from redis.asyncio import Redis

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.model import create_model
from homecare_ai.agents.outputs import ReplyPlan
from homecare_ai.agents.runtime import (
    CONVERSATION_TOO_LONG_REPLY,
    build_agent,
    classify_policy_refusal,
    compact_history_messages,
    run_turn,
)
from homecare_ai.agents.streaming_reply import stream_direct_verified_reply
from homecare_ai.cancellation import (
    CancellationToken,
    CooperativeCancellationMonitor,
    RunCancelledError,
)
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.config import Settings, get_settings
from homecare_ai.conversation.repository import (
    TERMINAL_RUN_STATUSES,
    ConversationStore,
    bound_reply,
)
from homecare_ai.conversation.service import (
    _build_turn_ui_blocks,
    sanitize_and_decode_image,
)
from homecare_ai.database import create_session_factory
from homecare_ai.metrics import METRICS
from homecare_ai.observability import configure_safe_logging, correlation_scope
from homecare_ai.queue import declare_run_queue, publish_pending_runs
from homecare_ai.stream import RunEventStream, RunHandoffStore
from homecare_ai.tools.references import ReferenceRegistry

logger = logging.getLogger(__name__)
ReplyWriter = Callable[[str], AsyncIterator[str]]
_ALLOWED_IMAGE_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})


async def _resolve_handoff_images(
    *,
    settings: Settings,
    gateway_http: httpx.AsyncClient,
    access_token: str,
    attachment_media_ids: tuple[str, ...],
    fallback_image: tuple[bytes, str] | None,
) -> list[tuple[bytes, str]]:
    """Fetch private/public media attachments via authorized read-url without stuffing bytes into Redis."""
    resolved: list[tuple[bytes, str]] = []
    if attachment_media_ids:
        headers: dict[str, str] = {"Authorization": f"Bearer {access_token}"}
        if settings.ai_gateway_secret is not None:
            secret = settings.ai_gateway_secret.get_secret_value().strip()
            if secret:
                headers["X-HomeCare-Gateway-Secret"] = secret
        for media_id in attachment_media_ids[: settings.ai_max_images_per_turn]:
            try:
                meta_res = await gateway_http.get(
                    f"/api/v1/media/{media_id}/read-url",
                    headers=headers,
                    timeout=min(10.0, settings.ai_gateway_timeout_seconds),
                )
                if meta_res.status_code != 200:
                    logger.warning(
                        "Failed to resolve read-url for media_id=%s status=%s",
                        media_id,
                        meta_res.status_code,
                    )
                    continue
                body = meta_res.json()
                data = body.get("data") if isinstance(body, dict) else None
                read_url = (
                    data.get("readUrl") or data.get("url")
                    if isinstance(data, dict)
                    else None
                )
                if not isinstance(read_url, str) or not read_url.strip():
                    continue
                read_url = read_url.strip()
                if read_url.startswith("/"):
                    img_res = await gateway_http.get(
                        read_url,
                        headers=headers,
                        timeout=min(15.0, settings.ai_gateway_timeout_seconds),
                    )
                else:
                    async with httpx.AsyncClient(
                        timeout=min(15.0, settings.ai_gateway_timeout_seconds),
                        follow_redirects=True,
                    ) as ext_client:
                        img_res = await ext_client.get(read_url)
                if img_res.status_code != 200:
                    continue
                raw = img_res.content
                if not raw or len(raw) > settings.ai_max_image_bytes:
                    logger.warning(
                        "Skipping oversized/empty media_id=%s bytes=%s",
                        media_id,
                        len(raw),
                    )
                    continue
                raw_mime = (
                    (img_res.headers.get("content-type") or "")
                    .split(";", 1)[0]
                    .strip()
                    .lower()
                )
                if raw_mime not in _ALLOWED_IMAGE_MIMES:
                    raw_mime = "image/jpeg"
                clean_raw, clean_mime = sanitize_and_decode_image(
                    raw,
                    raw_mime,
                    max_bytes=settings.ai_max_image_bytes,
                )
                resolved.append((clean_raw, clean_mime))
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning(
                    "Unable to fetch attachment media_id=%s error=%s",
                    media_id,
                    type(exc).__name__,
                )
    if not resolved and fallback_image is not None:
        resolved.append(fallback_image)
    return resolved


async def _prepare_pending_run(
    store: ConversationStore,
    events: RunEventStream,
    run_id: UUID,
    prepared: dict[str, Any],
    *,
    settings: Settings,
    model: Model,
    gateway_http: httpx.AsyncClient,
    handoff_store: RunHandoffStore,
    agent: Agent[HomeCareContext, ReplyPlan] | None = None,
    cancel_token: CancellationToken | None = None,
) -> dict[str, Any] | None:
    handoff_id = UUID(str(prepared["handoff_id"]))
    handoff = await handoff_store.pop(handoff_id)
    if handoff is None:
        logger.warning("Run handoff expired or missing run_id=%s", run_id)
        return None
    owner_id = str(prepared["owner_id"])
    conversation_id = UUID(str(prepared["conversation_id"]))
    model_prompt = str(prepared["model_prompt"])
    correlation_id = prepared.get("correlation_id")
    has_image = bool(prepared.get("has_image"))

    conversation = await asyncio.to_thread(store.get, owner_id, conversation_id)
    if conversation is None:
        return None
    history = await asyncio.to_thread(store.history, owner_id, conversation_id, 8)
    # Per-turn budget: do not accumulate across prior turns in the same conversation.
    prior_usage: dict[str, int] = {}

    headers = {"Authorization": f"Bearer {handoff.access_token}"}
    if isinstance(correlation_id, str) and correlation_id:
        headers["X-Correlation-Id"] = correlation_id
    transport = HomeCareClient(
        gateway_http,
        read_limit=settings.ai_gateway_read_limit,
        headers=headers,
        timeout_seconds=settings.ai_gateway_timeout_seconds,
    )
    if cancel_token is not None:
        transport.bind_execution_context(cancel_token, cancel_token.deadline_at)
    clients = HomeCareClients(transport)
    from homecare_ai.context.hydrator import deserialize_confirmed_area

    raw_area = prepared.get("confirmed_area")
    confirmed_area = deserialize_confirmed_area(raw_area)
    refs = ReferenceRegistry(owner_id)
    refs.load_snapshot(conversation.issued_refs)

    pending_status_tasks: list[asyncio.Task[Any]] = []
    loop = asyncio.get_running_loop()

    def _emit_status(step: str, label: str) -> None:
        pending_status_tasks.append(
            loop.create_task(
                events.append(
                    run_id,
                    "status",
                    {"status": "RUNNING", "step": step, "label": label},
                )
            )
        )

    reads = HomeCareContext(
        clients,
        refs,
        confirmed_area=confirmed_area,
        prior_usage=dict(prior_usage),
        on_status=_emit_status,
        run_id=str(run_id),
        conversation_id=str(conversation_id),
        actor_email=handoff.actor_email,
        actor_phone=handoff.actor_phone,
        cancel_token=cancel_token,
        deadline_at=cancel_token.deadline_at if cancel_token is not None else None,
    )
    init_label = (
        "Đang phân tích hình ảnh & yêu cầu…" if has_image else "Đang phân tích yêu cầu…"
    )
    await events.append(
        run_id, "status", {"status": "RUNNING", "step": "thinking", "label": init_label}
    )

    cid = correlation_id if isinstance(correlation_id, str) else None
    # Deterministic policy guard runs BEFORE downloading/decoding any attached media.
    resolved_images = (
        []
        if classify_policy_refusal(model_prompt) is not None
        else await _resolve_handoff_images(
            settings=settings,
            gateway_http=gateway_http,
            access_token=handoff.access_token,
            attachment_media_ids=handoff.attachment_media_ids,
            fallback_image=handoff.image_content,
        )
    )
    with correlation_scope(cid):
        result = await run_turn(
            settings,
            model,
            reads,
            model_prompt,
            ModelMessagesTypeAdapter.validate_python(
                compact_history_messages(history or [])
            ),
            agent=agent,
            prior_usage=prior_usage,
            image_content=resolved_images[0] if resolved_images else None,
            images=resolved_images,
        )
        if pending_status_tasks:
            await asyncio.gather(*pending_status_tasks, return_exceptions=True)
        if result.failed or result.plan is None:
            if result.usage.get("error_type") == "UsageLimitExceeded":
                return {
                    "_failed": True,
                    "error_code": "CONVERSATION_TOO_LONG",
                    "error_reply": CONVERSATION_TOO_LONG_REPLY,
                }
            return None
        await events.append(
            run_id,
            "status",
            {
                "status": "RUNNING",
                "step": "rendering",
                "label": "Đang tổng hợp phản hồi…",
            },
        )
        ui_blocks = await _build_turn_ui_blocks(result, reads, owner_id)
    return {
        "source_text": bound_reply(result.reply.text),
        "reply_kind": result.reply.kind,
        "requested_fields": list(result.reply.requested_fields),
        "evidence_refs": list(result.reply.evidence_refs),
        "ui_blocks": ui_blocks,
        "usage": result.usage,
        "message_history": result.message_history,
        "issued_refs": reads.refs.export(),
    }


async def process_run(
    store: ConversationStore,
    events: RunEventStream,
    run_id: UUID,
    worker_id: str,
    writer: ReplyWriter,
    *,
    lease_seconds: int = 240,
    settings: Settings | None = None,
    model: Model | None = None,
    gateway_http: httpx.AsyncClient | None = None,
    handoff_store: RunHandoffStore | None = None,
    agent: Agent[HomeCareContext, ReplyPlan] | None = None,
    redis: Any | None = None,
) -> None:
    row = await asyncio.to_thread(store.claim_run, run_id, worker_id, lease_seconds)
    if row is None:
        return  # Duplicate delivery, cancelled run, or prior worker ownership.
    lease_epoch = row.lease_epoch or 0
    enable_timed_out = (
        settings.ai_enable_timed_out_status if settings is not None else False
    )
    poll_s = settings.ai_cancel_poll_interval_seconds if settings is not None else 0.5
    hb_s = settings.ai_lease_heartbeat_seconds if settings is not None else 15.0
    token = CancellationToken(
        run_id=run_id,
        worker_id=worker_id,
        lease_epoch=lease_epoch,
        deadline_at=row.deadline_at,
    )
    monitor = CooperativeCancellationMonitor(
        store=store,
        token=token,
        redis=redis,
        lease_seconds=lease_seconds,
        poll_interval_seconds=poll_s,
        heartbeat_interval_seconds=hb_s,
    )
    prepared: dict[str, Any] = dict(row.prepared_context or {})
    prepared_override: dict[str, Any] | None = None
    accumulated = ""
    await monitor.start()
    try:
        if token.is_cancelled():
            await _finalize_interrupted_run(
                store,
                events,
                run_id,
                worker_id,
                lease_epoch=lease_epoch,
                reason=token.reason or "cancelled",
                enable_timed_out=enable_timed_out,
                usage_status="KNOWN",
            )
            return

        if prepared.get("pending") is True:
            if (
                settings is None
                or model is None
                or gateway_http is None
                or handoff_store is None
            ):
                raise RuntimeError("worker async inference dependencies not configured")
            prep_task = asyncio.create_task(
                _prepare_pending_run(
                    store,
                    events,
                    run_id,
                    prepared,
                    settings=settings,
                    model=model,
                    gateway_http=gateway_http,
                    handoff_store=handoff_store,
                    agent=agent,
                    cancel_token=token,
                )
            )
            token.register_task(prep_task)
            try:
                resolved = await prep_task
            except (asyncio.CancelledError, RunCancelledError):
                if token.is_cancelled():
                    await _finalize_interrupted_run(
                        store,
                        events,
                        run_id,
                        worker_id,
                        lease_epoch=lease_epoch,
                        reason=token.reason or "cancelled",
                        enable_timed_out=enable_timed_out,
                        usage_status="ESTIMATED",
                    )
                    return
                raise
            if resolved is None or resolved.get("_failed") is True:
                err_code = (
                    str(resolved.get("error_code"))
                    if isinstance(resolved, dict) and resolved.get("error_code")
                    else None
                )
                err_reply = (
                    str(resolved.get("error_reply"))
                    if isinstance(resolved, dict) and resolved.get("error_reply")
                    else None
                )
                stopped = await asyncio.to_thread(
                    store.stop_run,
                    run_id,
                    worker_id,
                    cancelled=False,
                    error_reply=err_reply,
                    error_code=err_code,
                    usage_status="ESTIMATED",
                    lease_epoch=lease_epoch,
                    enable_timed_out_status=enable_timed_out,
                )
                if stopped:
                    await _emit_terminal_after_stop(
                        store,
                        events,
                        run_id,
                        err_code=err_code,
                        err_reply=err_reply,
                    )
                return
            if token.is_cancelled() or await asyncio.to_thread(
                store.is_cancel_requested,
                run_id,
                worker_id,
                lease_epoch=lease_epoch,
            ):
                await _finalize_interrupted_run(
                    store,
                    events,
                    run_id,
                    worker_id,
                    lease_epoch=lease_epoch,
                    reason=token.reason or "cancelled",
                    enable_timed_out=enable_timed_out,
                    usage=resolved.get("usage") if isinstance(resolved, dict) else None,
                    usage_status="KNOWN",
                )
                return
            prepared = resolved
            prepared_override = resolved
        else:
            await events.append(run_id, "status", {"status": "RUNNING"})

        source = prepared.get("source_text")
        if not isinstance(source, str) or not source or len(source) > 12000:
            stopped = await asyncio.to_thread(
                store.stop_run,
                run_id,
                worker_id,
                cancelled=False,
                usage_status="KNOWN",
                lease_epoch=lease_epoch,
                enable_timed_out_status=enable_timed_out,
            )
            if stopped:
                await events.append(run_id, "error", {"status": "FAILED"})
            return

        async for delta in writer(source):
            if token.is_cancelled() or await asyncio.to_thread(
                store.is_cancel_requested,
                run_id,
                worker_id,
                lease_epoch=lease_epoch,
            ):
                await _finalize_interrupted_run(
                    store,
                    events,
                    run_id,
                    worker_id,
                    lease_epoch=lease_epoch,
                    reason=token.reason or "cancelled",
                    enable_timed_out=enable_timed_out,
                    usage=prepared.get("usage") if isinstance(prepared, dict) else None,
                    usage_status="KNOWN",
                )
                return
            if not isinstance(delta, str) or not source.startswith(accumulated + delta):
                raise ValueError("model text differs from verified source")
            if delta:
                if not accumulated and not await asyncio.to_thread(
                    store.mark_streaming,
                    run_id,
                    worker_id,
                    lease_epoch=lease_epoch,
                ):
                    state = await asyncio.to_thread(store.inspect_run_state, run_id)
                    if (
                        state is not None
                        and state.get("worker_id") == worker_id
                        and state.get("lease_epoch") == lease_epoch
                        and state.get("status") not in TERMINAL_RUN_STATUSES
                    ):
                        inferred_reason = token.reason or (
                            "cancelled"
                            if state.get("cancel_requested")
                            else (
                                "deadline"
                                if token.is_past_deadline()
                                or (
                                    state.get("deadline_at") is not None
                                    and datetime.now(UTC) >= state["deadline_at"]
                                )
                                else "failed"
                            )
                        )
                        await _finalize_interrupted_run(
                            store,
                            events,
                            run_id,
                            worker_id,
                            lease_epoch=lease_epoch,
                            reason=inferred_reason,
                            enable_timed_out=enable_timed_out,
                            usage=prepared.get("usage")
                            if isinstance(prepared, dict)
                            else None,
                            usage_status="KNOWN",
                        )
                    else:
                        METRICS.inc("stale_write_rejections_total")
                    return
                await events.append(run_id, "delta", {"text": delta})
                accumulated += delta
        if accumulated != source:
            raise ValueError("incomplete model output")
        if await asyncio.to_thread(
            store.finish_run,
            run_id,
            worker_id,
            accumulated,
            prepared_override=prepared_override,
            lease_epoch=lease_epoch,
        ):
            from homecare_ai.presentation.composer import compose_lead_text

            ui_blocks = prepared.get("ui_blocks")
            lead_text = compose_lead_text(
                str(prepared.get("reply") or ""),
                ui_blocks if isinstance(ui_blocks, list) else [],
                reply_kind=str(prepared.get("reply_kind") or "") or None,
            )
            done_payload: dict[str, object] = {
                "status": "COMPLETED",
                "run_id": str(run_id),
                "version": row.version,
                "reply_kind": prepared.get("reply_kind"),
                "requested_fields": prepared.get("requested_fields", []),
            }
            if lead_text:
                done_payload["lead_text"] = lead_text
            if isinstance(ui_blocks, list) and ui_blocks:
                done_payload["ui_blocks"] = ui_blocks
            await events.append(run_id, "done", done_payload)
        else:
            # 0-row CAS miss on finish_run: re-read run state to distinguish cancel/deadline vs lost fencing.
            state = await asyncio.to_thread(store.inspect_run_state, run_id)
            if (
                state is not None
                and state.get("worker_id") == worker_id
                and state.get("lease_epoch") == lease_epoch
                and state.get("status") not in TERMINAL_RUN_STATUSES
            ):
                reason = "cancelled" if state.get("cancel_requested") else "deadline"
                await _finalize_interrupted_run(
                    store,
                    events,
                    run_id,
                    worker_id,
                    lease_epoch=lease_epoch,
                    reason=reason,
                    enable_timed_out=enable_timed_out,
                    usage=prepared.get("usage") if isinstance(prepared, dict) else None,
                    usage_status="KNOWN",
                )
            else:
                METRICS.inc("stale_write_rejections_total")
    except asyncio.CancelledError:
        if token.is_cancelled():
            await _finalize_interrupted_run(
                store,
                events,
                run_id,
                worker_id,
                lease_epoch=lease_epoch,
                reason=token.reason or "cancelled",
                enable_timed_out=enable_timed_out,
                usage_status="ESTIMATED",
            )
            return
        await asyncio.shield(
            asyncio.to_thread(
                store.stop_run,
                run_id,
                worker_id,
                cancelled=False,
                usage_status="UNKNOWN",
                lease_epoch=lease_epoch,
                enable_timed_out_status=enable_timed_out,
            )
        )
        raise
    except Exception as exc:  # noqa: BLE001 - persist terminal failure before ack
        logger.warning(
            "AI run failed run_id=%s error_type=%s", run_id, type(exc).__name__
        )
        stopped = await asyncio.to_thread(
            store.stop_run,
            run_id,
            worker_id,
            cancelled=False,
            usage_status="UNKNOWN",
            lease_epoch=lease_epoch,
            enable_timed_out_status=enable_timed_out,
        )
        if stopped:
            try:
                await _emit_terminal_after_stop(store, events, run_id)
            except Exception as terminal_exc:  # noqa: BLE001 - GET reconciles PostgreSQL
                logger.warning(
                    "Terminal run event unavailable run_id=%s error_type=%s",
                    run_id,
                    type(terminal_exc).__name__,
                )
    finally:
        await monitor.stop()


async def _finalize_interrupted_run(
    store: ConversationStore,
    events: RunEventStream,
    run_id: UUID,
    worker_id: str,
    *,
    lease_epoch: int,
    reason: str,
    enable_timed_out: bool,
    usage: dict[str, Any] | None = None,
    usage_status: str = "ESTIMATED",
) -> None:
    if reason == "fencing_lost":
        METRICS.inc("stale_write_rejections_total")
        return
    stopped = await asyncio.to_thread(
        store.stop_run,
        run_id,
        worker_id,
        cancelled=(reason == "cancelled"),
        timed_out=(reason == "deadline"),
        usage=usage,
        usage_status=usage_status,
        lease_epoch=lease_epoch,
        enable_timed_out_status=enable_timed_out,
    )
    if stopped:
        await _emit_terminal_after_stop(store, events, run_id)


async def _emit_terminal_after_stop(
    store: ConversationStore,
    events: RunEventStream,
    run_id: UUID,
    *,
    err_code: str | None = None,
    err_reply: str | None = None,
) -> None:
    persisted = await asyncio.to_thread(store.get_run_status, run_id)
    if persisted == "CANCELLED":
        await events.append(run_id, "cancelled", {"status": "CANCELLED"})
    elif persisted == "TIMED_OUT":
        await events.append(
            run_id,
            "error",
            {"status": "TIMED_OUT", "code": err_code or "RUN_TIMED_OUT"},
        )
    else:
        err_payload: dict[str, object] = {"status": "FAILED"}
        if err_code:
            err_payload["code"] = err_code
        if err_reply:
            err_payload["message"] = err_reply
        await events.append(run_id, "error", err_payload)


async def _publish_loop(
    store: ConversationStore,
    channel: aio_pika.abc.AbstractChannel,
    *,
    enable_timed_out_status: bool = True,
) -> None:
    while True:
        try:
            await publish_pending_runs(store, channel.default_exchange)
            await asyncio.to_thread(
                store.recover_stale_leases,
                enable_timed_out_status=enable_timed_out_status,
            )
            await asyncio.to_thread(store.reconcile_expired_reservations)
        except Exception as exc:  # noqa: BLE001 - retry outbox & sweepers
            logger.warning(
                "Run outbox/sweeper loop failed error_type=%s", type(exc).__name__
            )
        await asyncio.sleep(0.2)


async def run_worker(settings: Settings) -> None:
    engine, sessions = create_session_factory(settings)
    store = ConversationStore(sessions)
    redis = Redis.from_url(settings.ai_redis_url, decode_responses=False)
    events = RunEventStream(redis)
    gateway_http = httpx.AsyncClient(
        base_url=str(settings.ai_gateway_url).rstrip("/"),
        timeout=settings.ai_gateway_timeout_seconds,
    )
    model = create_model(settings)
    agent = build_agent(settings, model)
    gateway_secret = (
        settings.ai_gateway_secret.get_secret_value().strip()
        if settings.ai_gateway_secret is not None
        else ""
    )
    handoff_store = (
        RunHandoffStore(
            redis,
            gateway_secret,
            ttl_seconds=min(360, max(180, int(settings.llm_timeout_seconds) + 60)),
        )
        if gateway_secret
        else None
    )
    rabbit = await aio_pika.connect_robust(settings.ai_rabbitmq_url)
    channel = await rabbit.channel(publisher_confirms=True)
    await channel.set_qos(prefetch_count=1)
    queue = await declare_run_queue(channel)
    worker_id = str(uuid4())

    publisher = asyncio.create_task(
        _publish_loop(
            store,
            channel,
            enable_timed_out_status=settings.ai_enable_timed_out_status,
        )
    )
    try:
        async with queue.iterator() as messages:
            async for message in messages:
                async with message.process(requeue=False):
                    try:
                        run_id = UUID(message.body.decode("ascii"))
                    except (ValueError, UnicodeDecodeError):
                        logger.warning("Invalid run job discarded")
                        continue
                    await process_run(
                        store,
                        events,
                        run_id,
                        worker_id,
                        stream_direct_verified_reply,
                        lease_seconds=int(settings.llm_timeout_seconds) + 60,
                        settings=settings,
                        model=model,
                        gateway_http=gateway_http,
                        handoff_store=handoff_store,
                        agent=agent,
                        redis=redis,
                    )
    finally:
        publisher.cancel()
        await asyncio.gather(publisher, return_exceptions=True)
        await gateway_http.aclose()
        await rabbit.close()
        await redis.aclose()
        engine.dispose()


def main() -> None:
    settings = get_settings()
    configure_safe_logging(settings.log_level)
    asyncio.run(run_worker(settings))


if __name__ == "__main__":
    main()
