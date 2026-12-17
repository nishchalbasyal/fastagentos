"""M2.5.1 schema (revision 0007: neutral runtime contract) against a real PostgreSQL database.

Each test moves between "0006" and "0007", never "head", so later revisions do not change
what is checked here.
"""

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from tests.integration.conftest import _REPO_ROOT

_PROJECT = "00000000-0000-7000-8000-000000000001"
_SESSION = "00000000-0000-7000-8000-000000000002"


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


def _rows(url: str, sql: str) -> list[tuple[object, ...]]:
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            return [tuple(row) for row in connection.execute(text(sql))]
    finally:
        engine.dispose()


def _execute(url: str, sql: str) -> None:
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text(sql))
    finally:
        engine.dispose()


def _seed_at_0006(url: str) -> None:
    command.upgrade(_config(url), "0006")
    _execute(
        url,
        "INSERT INTO projects (id, name, slug, goal, repo_path, base_branch, budget_usd) "
        f"VALUES ('{_PROJECT}', 'n', 's', 'g', '/r', 'main', 5)",
    )
    _execute(
        url,
        "INSERT INTO sessions (id, project_id, role, status, max_turns, budget_usd, "
        f"sdk_session_id) VALUES ('{_SESSION}', '{_PROJECT}', 'master', 'completed', 5, 1, "
        "'sdk-old')",
    )
    _execute(
        url,
        "INSERT INTO checkpoints (id, session_id, seq, reason, progress, cost_usd, turns, "
        f"sdk_session_id) VALUES (gen_random_uuid(), '{_SESSION}', 1, 'progress', '{{}}', 0, 0, "
        "'sdk-old')",
    )


def _columns(url: str, table: str) -> set[str]:
    return {
        str(row[0])
        for row in _rows(
            url,
            "SELECT column_name FROM information_schema.columns "
            f"WHERE table_schema = 'public' AND table_name = '{table}'",
        )
    }


def test_m251_revision_follows_feedback_revision() -> None:
    revision = ScriptDirectory.from_config(_config("postgresql://unused")).get_revision("0007")

    assert revision is not None
    assert revision.down_revision == "0006"


def test_upgrade_keeps_existing_sessions_and_names_their_runtime(fresh_db_url: str) -> None:
    _seed_at_0006(fresh_db_url)

    command.upgrade(_config(fresh_db_url), "0007")

    assert _rows(
        fresh_db_url, "SELECT provider, runtime, runtime_session_ref, resume_ref FROM sessions"
    ) == [("anthropic", "claude-agent-sdk", "sdk-old", None)]
    assert _rows(fresh_db_url, "SELECT runtime_session_ref FROM checkpoints") == [("sdk-old",)]
    assert "sdk_session_id" not in _columns(fresh_db_url, "sessions")
    assert "sdk_session_id" not in _columns(fresh_db_url, "checkpoints")


def test_new_sessions_must_name_their_provider_and_runtime(fresh_db_url: str) -> None:
    _seed_at_0006(fresh_db_url)
    command.upgrade(_config(fresh_db_url), "0007")

    nullable = {
        str(name): str(flag)
        for name, flag in _rows(
            fresh_db_url,
            "SELECT column_name, is_nullable FROM information_schema.columns "
            "WHERE table_name = 'sessions' AND column_name IN ('provider', 'runtime')",
        )
    }

    assert nullable == {"provider": "NO", "runtime": "NO"}


def test_downgrade_restores_sdk_session_ids(fresh_db_url: str) -> None:
    _seed_at_0006(fresh_db_url)
    command.upgrade(_config(fresh_db_url), "0007")

    command.downgrade(_config(fresh_db_url), "0006")

    assert _rows(fresh_db_url, "SELECT sdk_session_id FROM sessions") == [("sdk-old",)]
    assert _rows(fresh_db_url, "SELECT sdk_session_id FROM checkpoints") == [("sdk-old",)]
    assert {"provider", "runtime", "runtime_session_ref", "resume_ref"}.isdisjoint(
        _columns(fresh_db_url, "sessions")
    )
