"""AI-owned SQLAlchemy engine and session factory."""

from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from homecare_ai.config import Settings


def create_session_factory(
    settings: Settings,
) -> tuple[Engine, sessionmaker[Session]]:
    is_sqlite = settings.ai_database_url.startswith("sqlite")
    engine_kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "connect_args": {"check_same_thread": False} if is_sqlite else {},
    }
    if not is_sqlite:
        engine_kwargs.update(
            pool_size=settings.ai_db_pool_size,
            max_overflow=settings.ai_db_max_overflow,
            pool_timeout=10,
        )
    engine = create_engine(settings.ai_database_url, **engine_kwargs)
    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _configure_sqlite(dbapi_conn: Any, _: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    return engine, sessionmaker(bind=engine, expire_on_commit=False)
