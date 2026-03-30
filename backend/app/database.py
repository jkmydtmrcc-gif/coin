"""Async SQLAlchemy engine and session factory."""

from collections.abc import AsyncGenerator

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
engine = create_async_engine(
    settings.database_url,
    echo=False,
    future=True,
)
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def _migrate_sqlite_sync(sync_conn) -> None:
    """Add columns introduced in pro builds without Alembic (SQLite ALTER)."""
    insp = inspect(sync_conn)
    for table, col, ctype in (
        ("app_runtime_flags", "paper_mode", "BOOLEAN DEFAULT 1"),
        ("app_runtime_flags", "total_sol_wallet", "FLOAT DEFAULT 10.0"),
        ("app_runtime_flags", "risk_percent_per_trade", "FLOAT DEFAULT 5.0"),
        ("positions", "is_paper", "BOOLEAN DEFAULT 0"),
        ("closed_trades", "is_paper", "BOOLEAN DEFAULT 0"),
        ("closed_trades", "position_opened_at", "DATETIME"),
    ):
        if not insp.has_table(table):
            continue
        cols = {c["name"] for c in insp.get_columns(table)}
        if col in cols:
            continue
        sync_conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ctype}"))


async def init_db() -> None:
    from app import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if "sqlite" in settings.database_url:
            await conn.run_sync(_migrate_sqlite_sync)
