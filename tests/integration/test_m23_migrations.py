"""M2.3 schema migration tests against PostgreSQL."""

import uuid

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import errors
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.integration.conftest import _REPO_ROOT


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


def _tables(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
            return set(result.scalars())
    finally:
        engine.dispose()


def _insert_agent(connection: object) -> uuid.UUID:
    agent_id = uuid.uuid4()
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO agents (id, slug, display_name, role, origin) "
            "VALUES (:id, 'frontend-developer', 'Frontend Developer', 'frontend-developer', "
            "'builtin')"
        ),
        {"id": agent_id},
    )
    return agent_id


def _insert_version(connection: object, agent_id: uuid.UUID, version: str) -> uuid.UUID:
    version_id = uuid.uuid4()
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO agent_versions "
            "(id, agent_id, version, instructions, definition, permissions, "
            "content_sha256, source) "
            "VALUES (:id, :agent_id, :version, 'Instructions', CAST('{}' AS jsonb), "
            "CAST('{}' AS jsonb), :digest, 'manual')"
        ),
        {
            "id": version_id,
            "agent_id": agent_id,
            "version": version,
            "digest": "a" * 64,
        },
    )
    return version_id


def test_upgrade_creates_m23_tables(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), "0003")
    assert {
        "agents",
        "agent_versions",
        "agent_skills",
        "agent_instances",
        "package_installations",
    } <= _tables(fresh_db_url)


def test_m23_migration_ancestry_is_0001() -> None:
    script_directory = ScriptDirectory.from_config(_config("postgresql://unused"))
    revision = script_directory.get_revision("0003")
    assert revision is not None
    assert revision.down_revision == "0001"


def test_schema_has_documented_indexes_checks_and_foreign_keys(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), "0003")
    engine = create_engine(fresh_db_url)
    try:
        with engine.connect() as connection:
            indexes = set(
                connection.execute(
                    text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
                ).scalars()
            )
            assert {
                "uq_agents_slug",
                "ix_agents_role_enabled",
                "uq_agent_versions_agent_version",
                "ix_agent_versions_agent_created_at",
                "uq_agent_skills_version_name",
                "ix_agent_instances_project_status",
                "uq_package_installations_package_version_digest",
                "ix_package_installations_package_installed_at",
            } <= indexes

            checks = set(
                connection.execute(
                    text("SELECT conname FROM pg_constraint WHERE contype = 'c'")
                ).scalars()
            )
            assert {
                "ck_agents_origin",
                "ck_agent_versions_status",
                "ck_agent_versions_source",
                "ck_agent_instances_status",
                "ck_package_installations_source",
                "ck_package_installations_status",
            } <= checks

            foreign_keys = {
                row.conname: row.confdeltype
                for row in connection.execute(
                    text(
                        "SELECT conname, confdeltype FROM pg_constraint "
                        "WHERE contype = 'f' AND conrelid::regclass::text IN "
                        "('agent_versions', 'agent_skills', 'agent_instances')"
                    )
                )
            }
            assert foreign_keys["fk_agent_versions_agent_id_agents"] == "r"
            assert (
                foreign_keys["fk_agent_versions_package_installation_id_package_installations"]
                == "n"
            )
            assert foreign_keys["fk_agent_skills_agent_version_id_agent_versions"] == "c"
            assert foreign_keys["fk_agent_instances_project_id_projects"] == "c"
            assert foreign_keys["fk_agent_instances_agent_version_id_agent_versions"] == "r"
            instance_columns = set(
                connection.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'agent_instances'"
                    )
                ).scalars()
            )
            assert "task_id" not in instance_columns
    finally:
        engine.dispose()


def test_agent_version_is_immutable_except_status(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), "0003")
    engine = create_engine(fresh_db_url)
    try:
        with engine.begin() as connection:
            agent_id = _insert_agent(connection)
            _insert_version(connection, agent_id, "0.1.0")
        with pytest.raises(DBAPIError) as raised, engine.begin() as connection:
            connection.execute(text("UPDATE agent_versions SET instructions = 'x'"))
        assert isinstance(raised.value.orig, errors.RestrictViolation)
        with engine.begin() as connection:
            connection.execute(text("UPDATE agent_versions SET status = 'disabled'"))
            assert (
                connection.execute(text("SELECT status FROM agent_versions")).scalar_one()
                == "disabled"
            )
    finally:
        engine.dispose()


def test_agent_skill_and_instance_delete_actions(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), "0003")
    engine = create_engine(fresh_db_url)
    try:
        with engine.begin() as connection:
            agent_id = _insert_agent(connection)
            removable_version = _insert_version(connection, agent_id, "0.1.0")
            connection.execute(
                text(
                    "INSERT INTO agent_skills "
                    "(id, agent_version_id, name, description, content, content_sha256) "
                    "VALUES (:id, :version_id, 'skill', 'description', 'content', :digest)"
                ),
                {
                    "id": uuid.uuid4(),
                    "version_id": removable_version,
                    "digest": "b" * 64,
                },
            )
            connection.execute(
                text("DELETE FROM agent_versions WHERE id = :id"), {"id": removable_version}
            )
            assert connection.execute(text("SELECT count(*) FROM agent_skills")).scalar_one() == 0

            project_id = uuid.uuid4()
            connection.execute(
                text(
                    "INSERT INTO projects "
                    "(id, name, slug, goal, repo_path, base_branch, budget_usd) "
                    "VALUES (:id, 'Project', 'm23-project', 'Goal', '/repo', 'main', 5)"
                ),
                {"id": project_id},
            )
            version_id = _insert_version(connection, agent_id, "0.2.0")
            connection.execute(
                text(
                    "INSERT INTO agent_instances "
                    "(id, project_id, agent_version_id, display_name) "
                    "VALUES (:id, :project_id, :version_id, 'Frontend Developer #1')"
                ),
                {"id": uuid.uuid4(), "project_id": project_id, "version_id": version_id},
            )
            connection.execute(text("DELETE FROM projects WHERE id = :id"), {"id": project_id})
            assert (
                connection.execute(text("SELECT count(*) FROM agent_instances")).scalar_one() == 0
            )
    finally:
        engine.dispose()


def test_downgrade_to_base_removes_m23_objects(fresh_db_url: str) -> None:
    config = _config(fresh_db_url)
    command.upgrade(config, "0003")
    command.downgrade(config, "base")
    assert _tables(fresh_db_url) == {"alembic_version"}
    engine = create_engine(fresh_db_url)
    try:
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        "SELECT proname FROM pg_proc "
                        "WHERE proname = 'agentos_agent_versions_immutable'"
                    )
                ).all()
                == []
            )
    finally:
        engine.dispose()
