"""Async PostgreSQL engine and session factory."""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def create_engine(database_url: str) -> AsyncEngine:
    """Create a configured async engine for a PostgreSQL URL."""
    return create_async_engine(
        database_url,
        pool_size=10,
        max_overflow=5,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={
            "options": "-c statement_timeout=30s -c idle_in_transaction_session_timeout=60s",
            "application_name": "agentos",
            "connect_timeout": 5,
        },
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create sessions that retain committed object state."""
    return async_sessionmaker(engine, expire_on_commit=False)


async def check_database(engine: AsyncEngine, timeout_s: float = 2.0) -> bool:
    """Return whether the database responds to SELECT 1 within the timeout."""
    try:
        async with asyncio.timeout(timeout_s):
            async with engine.connect() as connection:
                return int(await connection.scalar(text("SELECT 1"))) == 1
    except Exception:
        return False
