"""AI-owned SQLAlchemy engine and session factory."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from homecare_ai.config import Settings


def create_session_factory(
    settings: Settings,
) -> tuple[Engine, sessionmaker[Session]]:
    engine = create_engine(settings.ai_database_url, pool_pre_ping=True)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)
