import asyncio
import time
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

import agentos.api.health
from agentos.api.app import create_app
from agentos.core.settings import Settings
from agentos.infrastructure.storage.postgres.engine import create_engine

_DEAD_URL = "postgresql+psycopg://u:p@127.0.0.1:1/x"


def _not_ready_docker() -> SimpleNamespace:
    return SimpleNamespace(
        state=SimpleNamespace(value="not running"),
        engine_name=None,
        endpoint=None,
        fix="Start Docker Desktop.",
    )


def _settings() -> Settings:
    return Settings(_env_file=None, postgres_password="x")


async def test_health_503_when_database_down(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _docker_not_running(*, timeout_s: float) -> SimpleNamespace:
        assert timeout_s == 2
        return _not_ready_docker()

    monkeypatch.setattr(
        agentos.api.health, "get_docker_readiness", _docker_not_running, raising=False
    )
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
    assert response.json() == {
        "status": "error",
        "database": "unavailable",
        "docker": {
            "state": "not running",
            "engine_name": None,
            "endpoint": None,
            "fix": "Start Docker Desktop.",
        },
    }
    assert elapsed < 3
    assert "127.0.0.1:1" not in response.text


async def test_health_includes_docker_readiness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _database_ok(_engine: AsyncEngine) -> bool:
        return True

    async def _docker_not_running(*, timeout_s: float) -> SimpleNamespace:
        assert timeout_s == 2
        return _not_ready_docker()

    monkeypatch.setattr(agentos.api.health, "check_database", _database_ok)
    monkeypatch.setattr(
        agentos.api.health, "get_docker_readiness", _docker_not_running, raising=False
    )
    engine = create_engine(_DEAD_URL)
    app = create_app(_settings(), engine=engine)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            response = await client.get("/api/health")
    finally:
        await engine.dispose()
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["docker"] == {
        "state": "not running",
        "engine_name": None,
        "endpoint": None,
        "fix": "Start Docker Desktop.",
    }


async def test_health_runs_database_and_docker_checks_concurrently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_started = asyncio.Event()
    docker_started = asyncio.Event()

    async def _database_ok(_engine: AsyncEngine) -> bool:
        database_started.set()
        await asyncio.wait_for(docker_started.wait(), timeout=0.5)
        return True

    async def _docker_ready(*, timeout_s: float) -> SimpleNamespace:
        assert timeout_s == 2
        docker_started.set()
        await asyncio.wait_for(database_started.wait(), timeout=0.5)
        return SimpleNamespace(
            state=SimpleNamespace(value="ready"),
            engine_name="Docker Desktop",
            endpoint="unix:///Users/example/.docker/run/docker.sock",
            fix="No action needed.",
        )

    monkeypatch.setattr(agentos.api.health, "check_database", _database_ok)
    monkeypatch.setattr(agentos.api.health, "get_docker_readiness", _docker_ready)
    engine = create_engine(_DEAD_URL)
    app = create_app(_settings(), engine=engine)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            response = await client.get("/api/health")
    finally:
        await engine.dispose()
    assert response.status_code == 200
    assert database_started.is_set()
    assert docker_started.is_set()


async def test_health_status_depends_only_on_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _database_down(_engine: AsyncEngine) -> bool:
        return False

    async def _docker_ready(*, timeout_s: float) -> SimpleNamespace:
        assert timeout_s == 2
        return SimpleNamespace(
            state=SimpleNamespace(value="ready"),
            engine_name="Docker Desktop",
            endpoint="unix:///Users/example/.docker/run/docker.sock",
            fix="No action needed.",
        )

    monkeypatch.setattr(agentos.api.health, "check_database", _database_down)
    monkeypatch.setattr(agentos.api.health, "get_docker_readiness", _docker_ready)
    engine = create_engine(_DEAD_URL)
    app = create_app(_settings(), engine=engine)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            response = await client.get("/api/health")
    finally:
        await engine.dispose()
    assert response.status_code == 503
    assert response.json()["status"] == "error"
    assert response.json()["docker"]["state"] == "ready"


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
