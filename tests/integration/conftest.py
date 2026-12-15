"""Isolated PostgreSQL fixtures for integration tests."""

import os
import secrets
import shutil
import subprocess
import tempfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from agentos.infrastructure.storage.postgres.engine import create_engine
from tests.integration.compose_env import compose_project_name, db_port

_REPO_ROOT = Path(__file__).resolve().parents[2]
_COMPOSE_FILE = _REPO_ROOT / "docker-compose.yml"


@pytest.fixture(scope="session")
def pg_admin_url() -> Iterator[str]:
    """Yield the test administrator URL, starting and cleaning up isolated Docker PG."""
    external_url = os.environ.get("AGENTOS_TEST_DATABASE_URL")
    if external_url:
        yield external_url
        return

    if shutil.which("docker") is None:
        pytest.fail(
            "Docker is required for integration tests; install Docker or set "
            "AGENTOS_TEST_DATABASE_URL to a dedicated test database."
        )

    # Validate before any docker command: the project name decides what `down -v` deletes.
    project = compose_project_name(os.environ)
    port = db_port(os.environ)
    password = secrets.token_hex(32)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as env_file:
        env_file.write(
            f"POSTGRES_USER=agentos_test\n"
            f"POSTGRES_DB=agentos_test\n"
            f"POSTGRES_PASSWORD={password}\n"
            f"AGENTOS_DB_PORT={port}\n"
        )
        env_file_path = Path(env_file.name)

    compose_env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("POSTGRES_") and not key.startswith("AGENTOS_")
    }
    command = [
        "docker",
        "compose",
        "--project-name",
        project,
        "--file",
        str(_COMPOSE_FILE),
        "--env-file",
        str(env_file_path),
    ]
    try:
        try:
            subprocess.run(
                [*command, "up", "-d", "--wait"],
                cwd=_REPO_ROOT,
                env=compose_env,
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            pytest.fail(f"Could not start isolated test PostgreSQL: {exc.stderr.strip()}")
        except OSError as exc:
            pytest.fail(f"Could not start isolated test PostgreSQL: {exc}")

        yield f"postgresql+psycopg://agentos_test:{password}@127.0.0.1:{port}/agentos_test"
    finally:
        try:
            subprocess.run(
                [*command, "down", "-v", "--remove-orphans"],
                cwd=_REPO_ROOT,
                env=compose_env,
                check=True,
                capture_output=True,
                text=True,
            )
        finally:
            env_file_path.unlink(missing_ok=True)


@pytest.fixture
def fresh_db_url(pg_admin_url: str) -> Iterator[str]:
    """Create and drop a fresh database for one test."""
    database_name = f"t_{secrets.token_hex(8)}"
    admin_url = make_url(pg_admin_url)
    admin_engine = create_sync_engine(
        admin_url.set(database="postgres").render_as_string(hide_password=False),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with admin_engine.connect() as connection:
            connection.exec_driver_sql(f'CREATE DATABASE "{database_name}"')
        yield admin_url.set(database=database_name).render_as_string(hide_password=False)
    finally:
        with admin_engine.connect() as connection:
            connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)')
        admin_engine.dispose()


@pytest.fixture
def migrated_db_url(fresh_db_url: str) -> str:
    """Return a fresh database upgraded to the latest Alembic revision."""
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = fresh_db_url
    command.upgrade(config, "head")
    return fresh_db_url


@pytest.fixture
async def engine(fresh_db_url: str) -> AsyncIterator[AsyncEngine]:
    """Create and dispose an async engine connected to one fresh database."""
    database_engine = create_engine(fresh_db_url)
    try:
        yield database_engine
    finally:
        await database_engine.dispose()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark every integration test so the suite can be selected explicitly."""
    marker = pytest.mark.integration
    integration_root = _REPO_ROOT / "tests" / "integration"
    for item in items:
        if Path(item.path).is_relative_to(integration_root):
            marker(item)
