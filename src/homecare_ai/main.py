"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response, status
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint

from homecare_ai.agents.model import create_model
from homecare_ai.config import get_settings
from homecare_ai.conversation.repository import ConversationStore
from homecare_ai.conversation.service import ConversationService
from homecare_ai.database import create_session_factory
from homecare_ai.observability import correlation_scope

settings = get_settings()


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    engine, sessions = create_session_factory(settings)
    application.state.engine = engine
    application.state.conversation_service = ConversationService(
        settings,
        create_model(settings),
        ConversationStore(sessions),
    )
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.middleware("http")
async def add_correlation_id(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    with correlation_scope() as correlation_id:
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation_id
        return response


@app.get("/health", include_in_schema=False)
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready", include_in_schema=False)
async def ready(request: Request) -> dict[str, str]:
    engine = getattr(request.app.state, "engine", None)
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "not ready")
    try:
        schema = inspect(engine)
        if not schema.has_table("ai_conversations") or not schema.has_table("ai_turns"):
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
