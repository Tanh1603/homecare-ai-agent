"""Owner-scoped HTTP endpoints for customer AI conversations."""

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, StreamingResponse

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.auth import (
    AuthenticatedActor,
    AuthenticationError,
    AuthorizationError,
    SupabaseJwtVerifier,
    verify_gateway_secret,
)
from homecare_ai.cancellation import publish_cancel_signal
from homecare_ai.clients.homecare import (
    ConfirmedArea,
    HomeCareClient,
    HomeCareClients,
    ReadStatus,
)
from homecare_ai.config import Settings
from homecare_ai.conversation.schemas import (
    ApiEnvelope,
    ConversationMessagesView,
    ConversationUpdateInput,
    ConversationView,
    StudyTelemetryAck,
    StudyTelemetryBatchInput,
    TurnInput,
    TurnView,
)
from homecare_ai.conversation.service import (
    ConversationService,
    PreparationUnavailable,
    QuotaExceededError,
)
from homecare_ai.observability import current_correlation_id
from homecare_ai.stream import RunEvent, RunEventStream, valid_cursor
from homecare_ai.tools.references import ReferenceRegistry

router = APIRouter(prefix="/api/v1/ai", tags=["ai-conversations"])


def envelope_response(
    status_code: int,
    message: str,
    data: Any,
    *,
    error_code: str | None = None,
) -> JSONResponse:
    payload = ApiEnvelope(
        success=error_code is None and status_code < 400,
        code=status_code,
        errorCode=error_code,
        message=message,
        data=data,
        traceId=current_correlation_id(),
    )
    return JSONResponse(
        content=payload.model_dump(mode="json", exclude_none=True),
        status_code=status_code,
    )


async def _require_actor(request: Request) -> AuthenticatedActor:
    settings: Settings = request.app.state.settings
    expected_secret = (
        settings.ai_gateway_secret.get_secret_value().strip()
        if settings.ai_gateway_secret is not None
        else ""
    )
    if not expected_secret:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "gateway origin boundary is not configured",
        )
    if not verify_gateway_secret(
        request.headers.get("X-Internal-Gateway-Secret"), expected_secret
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "direct access without trusted gateway origin is forbidden",
        )
    if any(value.strip() for value in request.headers.getlist("X-Organization-Id")):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "organization scope is not supported on personal AI conversations",
        )
    verifier: SupabaseJwtVerifier | None = getattr(
        request.app.state, "jwt_verifier", None
    )
    if verifier is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "authentication verifier is not configured",
        )
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.casefold() != "bearer" or not token.strip():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    try:
        return await verifier.verify(token.strip())
    except AuthenticationError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    except AuthorizationError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc


def _service(request: Request) -> ConversationService:
    service: ConversationService | None = getattr(
        request.app.state, "conversation_service", None
    )
    if service is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "conversation service unavailable"
        )
    return service


ActorDep = Annotated[AuthenticatedActor, Depends(_require_actor)]
ServiceDep = Annotated[ConversationService, Depends(_service)]


async def _resolve_confirmed_area(
    clients: HomeCareClients, address_id: UUID | None
) -> ConfirmedArea | None:
    if address_id is not None:
        res = await clients.household.get_address(address_id)
        if res.status is ReadStatus.REAUTH_REQUIRED:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired")
        if res.status in {ReadStatus.INACCESSIBLE, ReadStatus.INVALID}:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "selected service address is invalid or inaccessible",
            )
        if res.status is ReadStatus.UNAVAILABLE:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "selected service address could not be verified",
            )
        if res.status is not ReadStatus.OK or not res.data:
            return None
        return _area_from_address(res.data)
    listed = await clients.household.list_addresses()
    if listed.status is ReadStatus.REAUTH_REQUIRED:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired")
    if listed.status is not ReadStatus.OK or not listed.data:
        return None
    default = next(
        (row for row in listed.data if row.get("defaultShipping") is True), None
    )
    if default is not None:
        return _area_from_address(default)
    if len(listed.data) == 1:
        return _area_from_address(listed.data[0])
    return None


def _area_from_address(row: dict[str, Any]) -> ConfirmedArea | None:
    province = row.get("provinceCode")
    ward = row.get("wardCode")
    p_code = (
        province.strip() if isinstance(province, str) and province.strip() else None
    )
    w_code = ward.strip() if isinstance(ward, str) and ward.strip() else None
    if p_code is None and w_code is None:
        return None
    return ConfirmedArea(province_code=p_code, ward_code=w_code)


@router.post(
    "/conversations",
    response_model=ApiEnvelope[ConversationView],
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(actor: ActorDep, service: ServiceDep) -> Response:
    created = await service.create(actor.subject)
    return envelope_response(
        status.HTTP_201_CREATED,
        "Conversation created",
        created,
    )


@router.get("/conversations", response_model=ApiEnvelope[list[ConversationView]])
async def list_conversations(
    actor: ActorDep,
    service: ServiceDep,
    limit: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=120),
) -> Response:
    items = await service.list_conversations(actor.subject, limit=limit, q=q)
    return envelope_response(status.HTTP_200_OK, "Conversations retrieved", items)


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ApiEnvelope[ConversationView],
)
async def update_conversation(
    conversation_id: UUID,
    patch: ConversationUpdateInput,
    actor: ActorDep,
    service: ServiceDep,
) -> Response:
    updated = await service.update_conversation(actor.subject, conversation_id, patch)
    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
    return envelope_response(status.HTTP_200_OK, "Conversation updated", updated)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: UUID, actor: ActorDep, service: ServiceDep
) -> Response:
    deleted = await service.delete_conversation(actor.subject, conversation_id)
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
    return envelope_response(
        status.HTTP_200_OK, "Conversation deleted", {"deleted": True}
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ApiEnvelope[ConversationView],
)
async def get_conversation(
    conversation_id: UUID, actor: ActorDep, service: ServiceDep
) -> Response:
    conversation = await service.get_conversation(actor.subject, conversation_id)
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
    return envelope_response(status.HTTP_200_OK, "Conversation retrieved", conversation)


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=ApiEnvelope[ConversationMessagesView],
)
async def list_conversation_messages(
    conversation_id: UUID,
    actor: ActorDep,
    service: ServiceDep,
    limit: int = Query(default=50, ge=1, le=100),
    before_version: int | None = Query(default=None, ge=1),
) -> Response:
    history = await service.list_messages(
        actor.subject,
        conversation_id,
        limit=limit,
        before_version=before_version,
    )
    if history is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
    return envelope_response(
        status.HTTP_200_OK, "Conversation messages retrieved", history
    )


@router.post(
    "/conversations/{conversation_id}/runs",
    response_model=ApiEnvelope[TurnView],
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_run(
    conversation_id: UUID,
    turn: TurnInput,
    request: Request,
    actor: ActorDep,
    service: ServiceDep,
) -> Response:
    try:
        replay = await service.preflight(actor.subject, conversation_id, turn)
        if replay is not None:
            return envelope_response(status.HTTP_202_ACCEPTED, "Run replayed", replay)
        settings: Settings = request.app.state.settings
        headers = {"Authorization": f"Bearer {actor.access_token}"}
        if correlation_id := current_correlation_id():
            headers["X-Correlation-Id"] = correlation_id
        clients = HomeCareClients(
            HomeCareClient(
                request.app.state.gateway_http,
                read_limit=settings.ai_gateway_read_limit,
                headers=headers,
            )
        )
        confirmed_area = await _resolve_confirmed_area(clients, turn.address_id)
        deps = HomeCareContext(
            clients,
            ReferenceRegistry(actor.subject),
            confirmed_area=confirmed_area,
            actor_email=actor.email,
            actor_phone=actor.phone,
        )
        run = await service.enqueue_turn(
            actor.subject,
            conversation_id,
            turn,
            deps,
            access_token=actor.access_token,
            correlation_id=current_correlation_id(),
        )
    except QuotaExceededError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except PreparationUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return envelope_response(status.HTTP_202_ACCEPTED, "Run queued", run)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ApiEnvelope[TurnView],
)
async def post_message(
    conversation_id: UUID,
    turn: TurnInput,
    request: Request,
    actor: ActorDep,
    service: ServiceDep,
) -> Response:
    try:
        replayed_view = await service.preflight(actor.subject, conversation_id, turn)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if replayed_view is not None:
        return envelope_response(
            status.HTTP_200_OK,
            "Turn replayed",
            replayed_view,
        )

    settings: Settings = request.app.state.settings
    gateway_http: httpx.AsyncClient = request.app.state.gateway_http
    headers = {"Authorization": f"Bearer {actor.access_token}"}
    if correlation_id := current_correlation_id():
        headers["X-Correlation-Id"] = correlation_id
    clients = HomeCareClients(
        HomeCareClient(
            gateway_http,
            read_limit=settings.ai_gateway_read_limit,
            headers=headers,
        )
    )
    confirmed_area = await _resolve_confirmed_area(clients, turn.address_id)
    deps = HomeCareContext(
        clients,
        ReferenceRegistry(actor.subject),
        confirmed_area=confirmed_area,
        actor_email=actor.email,
        actor_phone=actor.phone,
    )
    try:
        view = await service.process_turn(actor.subject, conversation_id, turn, deps)
    except QuotaExceededError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return envelope_response(
        status.HTTP_200_OK if view.replayed else status.HTTP_201_CREATED,
        "Turn replayed" if view.replayed else "Turn completed",
        view,
    )


@router.get(
    "/conversations/{conversation_id}/runs/{run_id}",
    response_model=ApiEnvelope[TurnView],
)
async def get_run(
    conversation_id: UUID,
    run_id: UUID,
    actor: ActorDep,
    service: ServiceDep,
) -> Response:
    run = await service.get_run(actor.subject, conversation_id, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    return envelope_response(status.HTTP_200_OK, "Run retrieved", run)


@router.post(
    "/conversations/{conversation_id}/runs/{run_id}/cancel",
    response_model=ApiEnvelope[TurnView],
)
async def cancel_run(
    conversation_id: UUID,
    run_id: UUID,
    request: Request,
    actor: ActorDep,
    service: ServiceDep,
) -> Response:
    run = await service.cancel_run(actor.subject, conversation_id, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    # Best-effort Redis Pub/Sub wake-up after DB commit (DB remains source of truth).
    run_events = getattr(request.app.state, "run_events", None)
    redis_client = getattr(run_events, "_redis", None)
    await publish_cancel_signal(redis_client, run_id)
    return envelope_response(status.HTTP_200_OK, "Run cancellation processed", run)


def _sse_event(event: RunEvent) -> str:
    data = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event.id}\nevent: {event.event}\ndata: {data}\n\n"


@router.get("/conversations/{conversation_id}/runs/{run_id}/stream")
async def stream_run(
    conversation_id: UUID,
    run_id: UUID,
    request: Request,
    actor: ActorDep,
    service: ServiceDep,
) -> StreamingResponse:
    # Authorize in PostgreSQL before touching Redis, including cursor validation.
    owned = await service.get_run(actor.subject, conversation_id, run_id)
    if owned is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    try:
        cursor = valid_cursor(request.headers.get("Last-Event-ID"))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    events: RunEventStream = request.app.state.run_events
    try:
        if not await events.ping():
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "run stream unavailable"
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "run stream unavailable"
        ) from exc

    async def frames() -> AsyncIterator[str]:
        current = cursor
        while True:
            if await request.is_disconnected():
                return
            batch = await events.read_after(run_id, current, block_ms=3000)
            for event in batch:
                current = event.id
                yield _sse_event(event)
                if event.event in {"done", "error", "cancelled"}:
                    return
            if not batch:
                latest = await service.get_run(actor.subject, conversation_id, run_id)
                if latest is None:
                    return
                if latest.status in {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}:
                    event_name = {
                        "COMPLETED": "done",
                        "FAILED": "error",
                        "CANCELLED": "cancelled",
                        "TIMED_OUT": "error",
                    }[latest.status]
                    payload: dict[str, Any] = {"status": latest.status}
                    payload["run_id"] = str(run_id)
                    payload["version"] = latest.version
                    if latest.status == "COMPLETED":
                        payload["reply"] = latest.reply
                        payload["reply_kind"] = latest.reply_kind
                        payload["requested_fields"] = latest.requested_fields
                        if latest.ui_blocks:
                            payload["ui_blocks"] = [
                                block.model_dump(mode="json", exclude_none=True)
                                for block in latest.ui_blocks
                            ]
                    # A terminal snapshot replaces accumulated client text.
                    yield f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                    return
                yield ": keepalive\n\n"

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/telemetry/events",
    response_model=ApiEnvelope[StudyTelemetryAck],
    status_code=status.HTTP_202_ACCEPTED,
)
async def record_study_telemetry(
    batch: StudyTelemetryBatchInput,
    actor: ActorDep,
    service: ServiceDep,
) -> Response:
    ack = await service.record_study_events(actor.subject, batch.events)
    return envelope_response(
        status.HTTP_202_ACCEPTED,
        "Study telemetry events recorded",
        ack.model_dump(mode="json"),
    )
