import time

from httpx import ASGITransport, AsyncClient

from agentos.api.app import create_app
from agentos.core.settings import Settings
from agentos.infrastructure.storage.postgres.engine import create_engine

_DEAD_URL = "postgresql+psycopg://u:p@127.0.0.1:1/x"


def _settings() -> Settings:
    return Settings(_env_file=None, postgres_password="x")


async def test_health_503_when_database_down() -> None:
    engine = create_engine(_DEAD_URL)
    app = create_app(_settings(), engine=engine)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as c:
            started = time.monotonic()
            response = await c.get("/api/health")
            elapsed = time.monotonic() - started
    finally:
        await engine.dispose()
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}
    assert elapsed < 3
    assert "127.0.0.1:1" not in response.text


async def test_foreign_host_rejected() -> None:
    engine = create_engine(_DEAD_URL)
    app = create_app(_settings(), engine=engine)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://evil.example"
        ) as c:
            response = await c.get("/api/health")
    finally:
        await engine.dispose()
    assert response.status_code == 400
