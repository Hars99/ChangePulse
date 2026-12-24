"""Database connection helpers used by readiness checks and migrations."""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings


@lru_cache
def get_engine() -> Engine:
    """Create the process-wide SQLAlchemy engine from typed settings."""

    settings = Settings()
    return create_engine(settings.database_url, pool_pre_ping=True)


def database_is_ready() -> bool:
    """Return whether the configured database accepts a minimal safe query."""

    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return False
    return True
