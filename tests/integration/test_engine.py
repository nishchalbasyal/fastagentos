import time
from typing import cast

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import QueuePool

from agentos.infrastructure.storage.postgres.engine import check_database, create_engine

pytestmark = pytest.mark.integration


async def test_connection_settings(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        assert (await connection.scalar(text("SHOW statement_timeout"))) == "30s"
        assert (await connection.scalar(text("SHOW idle_in_transaction_session_timeout"))) == "1min"
        assert (await connection.scalar(text("SHOW application_name"))) == "agentos"


async def test_pool_size(engine: AsyncEngine) -> None:
    assert cast(QueuePool, engine.pool).size() == 10


async def test_check_database_ok(engine: AsyncEngine) -> None:
    assert await check_database(engine) is True


async def test_check_database_closed_port_is_false_and_fast() -> None:
    engine = create_engine("postgresql+psycopg://u:p@127.0.0.1:1/x")
    started = time.monotonic()
    assert await check_database(engine) is False
    assert time.monotonic() - started < 3
    await engine.dispose()
