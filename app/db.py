"""Async engine, session factory and declarative base."""

import asyncio
import logging
from pathlib import Path

from sqlalchemy import Float, event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

logger = logging.getLogger(__name__)

#: Money columns: stored as REAL in SQLite, read back as float so the existing
#: float math keeps working.
MONEY = Float

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def database_url() -> str:
    """SQLite URLs are stored relative to the project root; make them absolute."""
    url = settings.database_url
    if url.startswith("sqlite+aiosqlite:///"):
        path = url[len("sqlite+aiosqlite:///"):]
        if not Path(path).is_absolute():
            absolute = (PROJECT_ROOT / path).resolve().as_posix()
            url = f"sqlite+aiosqlite:///{absolute}"
    return url


engine = create_async_engine(
    database_url(),
    echo=False,
    connect_args={"timeout": 30},
)


@event.listens_for(engine.sync_engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
    """Per-connection PRAGMAs: FK enforcement, WAL and busy timeout."""
    if engine.dialect.name != "sqlite":
        return
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


async def init_db() -> None:
    """Apply Alembic migrations to head (runs in a thread - the async env
    creates its own event loop there)."""
    from alembic.config import Config

    from alembic import command

    def _upgrade() -> None:
        cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
        command.upgrade(cfg, "head")

    await asyncio.to_thread(_upgrade)
    # Alembic's env.py calls fileConfig() which replaces the root handlers -
    # restore the single-file logging.
    from app.logging_setup import setup_logging

    setup_logging()
    logger.info("Database migrated to head")
