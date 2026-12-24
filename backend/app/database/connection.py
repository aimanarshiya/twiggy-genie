from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings

logger = logging.getLogger("twiggy_genie.database")


def create_engine_for_url(database_url: str, settings: Settings | None = None) -> Engine:
    """Create a SQLAlchemy engine for Direct or Supabase Session Pooler (port 5432).

    Transaction Pooler (port 6543 / PgBouncer) is intentionally NOT configured here
    because psycopg v3 server-side prepared statements require explicit tuning.
    Never log `database_url` or credentials.
    """
    cfg = settings or get_settings()
    if database_url.startswith("sqlite"):
        return create_engine(
            database_url,
            connect_args={"check_same_thread": False},
        )
    return create_engine(
        database_url,
        pool_pre_ping=cfg.db_pool_pre_ping,
        pool_size=cfg.db_pool_size,
        max_overflow=cfg.db_max_overflow,
    )


_settings = get_settings()
DATABASE_URL: str | None = _settings.require_database_url() if _settings.database_url else None

engine: Engine | None = (
    create_engine_for_url(DATABASE_URL, _settings) if DATABASE_URL else None
)

SessionLocal: sessionmaker[Session] | None = (
    sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    if engine is not None
    else None
)


def get_engine() -> Engine:
    """Return the configured SQLAlchemy engine, raising clearly if DATABASE_URL is absent."""
    global engine, SessionLocal, DATABASE_URL
    if engine is None:
        settings = get_settings()
        url = settings.require_database_url()
        DATABASE_URL = url
        engine = create_engine_for_url(url, settings)
        SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    return engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the configured sessionmaker."""
    get_engine()
    assert SessionLocal is not None
    return SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()


def check_database_connection(target_engine: Engine | None = None) -> dict[str, Any]:
    """Run a lightweight SELECT 1 probe without exposing connection strings or credentials."""
    try:
        eng = target_engine or get_engine()
        with eng.connect() as connection:
            value = connection.execute(text("SELECT 1")).scalar()
        return {"status": "healthy" if value == 1 else "unhealthy", "reachable": value == 1}
    except Exception as exc:
        logger.warning("Database health check failed", extra={"error_type": type(exc).__name__})
        return {"status": "unhealthy", "reachable": False, "error_type": type(exc).__name__}
