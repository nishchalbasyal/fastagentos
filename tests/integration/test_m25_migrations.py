"""M2.5 migration shape, constraints and ancestry tests."""

import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_REPO_ROOT = Path(__file__).resolve().parents[2]
_COMMIT = "c" * 40


def _config(database_url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = database_url
    return config


def _upgraded(url: str) -> str:
    command.upgrade(_config(url), "0006")
    return url


def _agent_version(connection: Connection) -> uuid.UUID:
    agent_id, version_id = uuid.uuid4(), uuid.uuid4()
    connection.execute(
        text(
            "INSERT INTO agents (id, slug, display_name, role, origin) "
            "VALUES (:id, :slug, 'Builder', 'builder', 'builtin')"
        ),
        {"id": agent_id, "slug": f"builder-{agent_id.hex[:8]}"},
    )
    connection.execute(
        text(
            "INSERT INTO agent_versions (id, agent_id, version, instructions, definition, "
            "permissions, content_sha256, source) VALUES (:id, :agent, '1.0.0', 'x', '{}', "
            "'{}', :sha, 'builtin')"
        ),
        {"id": version_id, "agent": agent_id, "sha": "0" * 64},
    )
    return version_id


def _insert_evaluation(
    connection: Connection, version_id: uuid.UUID, task_id: uuid.UUID, **values: object
) -> None:
    row = {"verdict": "pass", "attempt": 1, **values}
    connection.execute(
        text(
            "INSERT INTO evaluations (id, task_id, agent_version_id, attempt, verdict, "
            "evaluated_commit) VALUES (:id, :task, :version, :attempt, :verdict, :commit)"
        ),
        {"id": uuid.uuid4(), "task": task_id, "version": version_id, "commit": _COMMIT, **row},
    )


def test_m25_revision_follows_link_revision() -> None:
    revision = ScriptDirectory.from_config(_config("postgresql://unused")).get_revision("0006")

    assert revision is not None
    assert revision.down_revision == "0005"


def test_upgrade_creates_feedback_tables(fresh_db_url: str) -> None:
    engine = create_engine(_upgraded(fresh_db_url))
    try:
        assert {"evaluations", "human_feedback"} <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_evaluation_foreign_keys_and_no_task_link(fresh_db_url: str) -> None:
    engine = create_engine(_upgraded(fresh_db_url))
    try:
        keys = {
            tuple(fk["constrained_columns"]): (fk["referred_table"], fk["options"].get("ondelete"))
            for fk in inspect(engine).get_foreign_keys("evaluations")
        }
    finally:
        engine.dispose()

    assert keys == {
        ("workspace_id",): ("workspaces", "SET NULL"),
        ("agent_version_id",): ("agent_versions", "RESTRICT"),
    }


def test_evaluation_checks_and_unique_attempt(fresh_db_url: str) -> None:
    engine = create_engine(_upgraded(fresh_db_url))
    try:
        with engine.begin() as connection:
            version_id = _agent_version(connection)
            task_id = uuid.uuid4()
            _insert_evaluation(connection, version_id, task_id)
            row = connection.execute(
                text("SELECT flags, session_ids FROM evaluations WHERE task_id = :t"),
                {"t": task_id},
            ).one()
            assert (row.flags, row.session_ids) == ([], [])
        for bad in ({"verdict": "maybe"}, {"attempt": 0}, {}):
            with pytest.raises(IntegrityError), engine.begin() as connection:
                _insert_evaluation(connection, version_id, task_id, **bad)
    finally:
        engine.dispose()


def test_human_feedback_needs_rating_or_comment_and_valid_target(fresh_db_url: str) -> None:
    engine = create_engine(_upgraded(fresh_db_url))
    insert = text(
        "INSERT INTO human_feedback (id, target_type, target_id, rating, comment) "
        "VALUES (:id, :type, :target, :rating, :comment)"
    )
    good = {"type": "task", "target": uuid.uuid4(), "rating": 4, "comment": None}
    try:
        with engine.begin() as connection:
            connection.execute(insert, {"id": uuid.uuid4(), **good})
        for bad in ({"rating": 6}, {"rating": None}, {"type": "project"}):
            with pytest.raises(IntegrityError), engine.begin() as connection:
                connection.execute(insert, {"id": uuid.uuid4(), **good, **bad})
    finally:
        engine.dispose()


def test_downgrade_to_0005_removes_feedback_tables(fresh_db_url: str) -> None:
    command.downgrade(_config(_upgraded(fresh_db_url)), "0005")
    engine = create_engine(fresh_db_url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert not {"evaluations", "human_feedback"} & tables
    assert "workspaces" in tables
