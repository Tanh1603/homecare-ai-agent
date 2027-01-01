"""FastAPI application entry point."""

import asyncio
import ipaddress
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic_ai.models import Model
from redis.asyncio import Redis
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint

from homecare_ai.agents.model import create_model
from homecare_ai.auth import SupabaseJwtVerifier
from homecare_ai.config import Settings, get_settings
from homecare_ai.conversation.api import envelope_response
from homecare_ai.conversation.api import router as conversation_router
from homecare_ai.conversation.repository import ConversationStore
from homecare_ai.conversation.service import ConversationService
from homecare_ai.database import create_session_factory
from homecare_ai.metrics import METRICS
from homecare_ai.observability import configure_safe_logging, correlation_scope
from homecare_ai.stream import RunEventStream, RunHandoffStore

_HTTP_ERROR_CODES = {
    401: "UNAUTHENTICATED",
    403: "ACCESS_DENIED",
    404: "NOT_FOUND",
    409: "CONFLICT",
    422: "VALIDATION_FAILED",
    429: "RATE_LIMITED",
    503: "SERVICE_UNAVAILABLE",
}


def _is_internal_client(host: str) -> bool:
    if host in {"localhost", "testclient"}:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def _check_db_ready(engine: Engine) -> bool:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    schema = inspect(engine)
    if not all(
        schema.has_table(name)
        for name in ("ai_conversations", "ai_turns", "ai_run_outbox")
    ):
        return False
    turn_columns = {column["name"] for column in schema.get_columns("ai_turns")}
    return {"prepared_context", "worker_id", "cancel_requested"} <= turn_columns


def create_app(
    settings: Settings | None = None,
    *,
    model: Model | None = None,
    jwt_verifier: SupabaseJwtVerifier | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        active = settings or get_settings()
        configure_safe_logging(active.log_level)
        engine, sessions = create_session_factory(active)
        auth_http = httpx.AsyncClient(timeout=active.ai_gateway_timeout_seconds)
        gateway_http = httpx.AsyncClient(
            base_url=str(active.ai_gateway_url).rstrip("/"),
            timeout=active.ai_gateway_timeout_seconds,
        )
        verifier = jwt_verifier
        if verifier is None and active.has_jwt_verification_config:
            assert active.ai_jwt_issuer is not None and active.ai_jwks_url is not None
            verifier = SupabaseJwtVerifier(
                issuer=active.ai_jwt_issuer,
                audience=active.ai_jwt_audience,
                jwks_url=str(active.ai_jwks_url),
                client=auth_http,
            )
        application.state.settings = active
        application.state.engine = engine
        application.state.gateway_http = gateway_http
        run_redis = Redis.from_url(
            active.ai_redis_url, decode_responses=False, socket_timeout=15.0
        )
        application.state.run_events = RunEventStream(run_redis)
        gateway_secret = (
            active.ai_gateway_secret.get_secret_value().strip()
            if active.ai_gateway_secret is not None
            else ""
        )
        handoff_store = (
            RunHandoffStore(
                run_redis,
                gateway_secret,
                ttl_seconds=min(360, max(180, int(active.llm_timeout_seconds) + 60)),
            )
            if gateway_secret and model is None
            else None
        )
        application.state.run_handoffs = handoff_store
        application.state.jwt_verifier = verifier
        application.state.conversation_service = ConversationService(
            active,
            model or create_model(active),
            ConversationStore(sessions),
            handoff_store=handoff_store,
        )
        try:
            yield
        finally:
            await gateway_http.aclose()
            await auth_http.aclose()
            await run_redis.aclose()
            engine.dispose()

    is_prod = (settings or get_settings()).app_env == "production"
    application = FastAPI(
        title="homecare-ai",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    @application.middleware("http")
    async def add_correlation_id(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        with correlation_scope(request.headers.get("X-Correlation-Id")) as cid:
            response = await call_next(request)
            response.headers["X-Correlation-Id"] = cid
            return response

    @application.exception_handler(HTTPException)
    async def http_exception_handler(
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        if request.url.path.startswith("/api/v1/ai"):
            error_code = _HTTP_ERROR_CODES.get(exc.status_code, "REQUEST_ERROR")
            return envelope_response(
                exc.status_code, str(exc.detail), None, error_code=error_code
            )
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        if request.url.path.startswith("/api/v1/ai"):
            return envelope_response(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Validation failed",
                None,
                error_code="VALIDATION_FAILED",
            )
        return JSONResponse(
            {"detail": exc.errors()},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    @application.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/ready", include_in_schema=False)
    async def ready(request: Request) -> dict[str, str]:
        engine = getattr(request.app.state, "engine", None)
        if engine is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "not ready")
        try:
            has_tables = await asyncio.to_thread(_check_db_ready, engine)
            if not has_tables:
                raise HTTPException(
                    status.HTTP_503_SERVICE_UNAVAILABLE, "database schema missing"
                )
        except HTTPException:
            raise
        except SQLAlchemyError as exc:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable"
            ) from exc
        return {"status": "ready"}

    @application.get("/metrics", include_in_schema=False)
    async def metrics_endpoint(request: Request) -> PlainTextResponse:
        if is_prod:
            client_host = request.client.host if request.client else ""
            if not _is_internal_client(client_host):
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN, "metrics endpoint is internal-only"
                )
        return PlainTextResponse(METRICS.render_prometheus(), media_type="text/plain")

    application.include_router(conversation_router)
    return application


app = create_app()
