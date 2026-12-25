"""Migration and schema behaviour against a real PostgreSQL database."""

import uuid

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from psycopg import errors
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from agentos.infrastructure.storage.postgres.models import Base
from tests.integration.conftest import _REPO_ROOT


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


def _scalars(url: str, sql: str) -> list[str]:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return [str(row[0]) for row in connection.execute(text(sql))]
    finally:
        engine.dispose()


def _tables(url: str) -> set[str]:
    return set(_scalars(url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))


def _new_project(connection: object, slug: str) -> uuid.UUID:
    project_id = uuid.uuid4()
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO projects (id, name, slug, goal, repo_path, base_branch, budget_usd) "
            "VALUES (:id, 'n', :slug, 'g', '/r', 'main', 5)"
        ),
        {"id": project_id, "slug": slug},
    )
    return project_id


def test_upgrade_creates_tables(migrated_db_url: str) -> None:
    # Exact set at head after the M2.2-M2.4 integration; a new milestone adds its tables here.
    assert _tables(migrated_db_url) == {
        "alembic_version",
        # M2.1
        "projects",
        "events",
        "user_settings",
        # M2.2 Session Manager
        "sessions",
        "checkpoints",
        # M2.3 MultiAgent Manager and packages
        "agents",
        "agent_versions",
        "agent_skills",
        "agent_instances",
        "package_installations",
        # M2.4 Repo Manager
        "repositories",
        "workspaces",
        # M2.6 Master Agent
        "discovery_questions",
        "project_plans",
        "milestones",
        "tasks",
        "task_dependencies",
        # M2.5 Feedback Agent
        "evaluations",
        "human_feedback",
    }


def test_downgrade_removes_everything(migrated_db_url: str) -> None:
    command.downgrade(_config(migrated_db_url), "base")
    assert _tables(migrated_db_url) == {"alembic_version"}
    assert (
        _scalars(
            migrated_db_url,
            "SELECT proname FROM pg_proc WHERE proname = 'agentos_events_append_only'",
        )
        == []
    )


def test_up_down_up_cycle(fresh_db_url: str) -> None:
    config = _config(fresh_db_url)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    assert "events" in _tables(fresh_db_url)


def test_models_match_migration(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"compare_type": True})
            assert compare_metadata(context, Base.metadata) == []
    finally:
        engine.dispose()


def test_indexes_and_checks_exist(migrated_db_url: str) -> None:
    indexes = set(
        _scalars(migrated_db_url, "SELECT indexname FROM pg_indexes WHERE schemaname='public'")
    )
    assert {
        "uq_projects_slug",
        "ix_projects_status",
        "ix_events_project_id_id",
        "ix_events_type_id",
        "ix_events_session_id_id",
    } <= indexes
    checks = set(_scalars(migrated_db_url, "SELECT conname FROM pg_constraint WHERE contype = 'c'"))
    assert {"ck_projects_status", "ck_projects_budget_usd_positive"} <= checks


def test_project_defaults_and_checks(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    try:
        with engine.begin() as connection:
            _new_project(connection, "ok")
            row = connection.execute(text("SELECT status, spent_usd FROM projects")).one()
            assert row.status == "draft"
            assert row.spent_usd == 0
        with pytest.raises(IntegrityError) as bad_status, engine.begin() as connection:
            connection.execute(text("UPDATE projects SET status = 'bogus'"))
        assert isinstance(bad_status.value.orig, errors.CheckViolation)
        with pytest.raises(IntegrityError) as bad_budget, engine.begin() as connection:
            connection.execute(text("UPDATE projects SET budget_usd = 0"))
        assert isinstance(bad_budget.value.orig, errors.CheckViolation)
        with pytest.raises(IntegrityError) as duplicate, engine.begin() as connection:
            _new_project(connection, "ok")
        assert isinstance(duplicate.value.orig, errors.UniqueViolation)
    finally:
        engine.dispose()


def test_event_payload_defaults_to_empty_object(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO events (type, actor) VALUES ('a.b.c', 'system')"))
            payload = connection.execute(text("SELECT payload FROM events")).scalar_one()
        assert payload == {}
    finally:
        engine.dispose()


def _insert_event(connection: object) -> None:
    connection.execute(  # type: ignore[attr-defined]
        text("INSERT INTO events (type, actor) VALUES ('a.b.c', 'system')")
    )


def test_events_update_rejected(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    try:
        with engine.begin() as connection:
            _insert_event(connection)
        with pytest.raises(DBAPIError) as raised, engine.begin() as connection:
            connection.execute(text("UPDATE events SET actor = 'x'"))
        assert isinstance(raised.value.orig, errors.RestrictViolation)
        assert "append-only (UPDATE rejected)" in str(raised.value.orig)
    finally:
        engine.dispose()


def test_events_delete_rejected(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    try:
        with engine.begin() as connection:
            _insert_event(connection)
        with pytest.raises(DBAPIError) as raised, engine.begin() as connection:
            connection.execute(text("DELETE FROM events"))
        assert isinstance(raised.value.orig, errors.RestrictViolation)
        assert "append-only (DELETE rejected)" in str(raised.value.orig)
    finally:
        engine.dispose()


def test_events_truncate_rejected(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    try:
        with engine.begin() as connection:
            _insert_event(connection)
        with pytest.raises(DBAPIError) as raised, engine.begin() as connection:
            connection.execute(text("TRUNCATE events"))
        assert isinstance(raised.value.orig, errors.RestrictViolation)
        assert "append-only (TRUNCATE rejected)" in str(raised.value.orig)
    finally:
        engine.dispose()


def test_project_delete_cascades_to_its_events(migrated_db_url: str) -> None:
    engine = create_engine(migrated_db_url)
    try:
        with engine.begin() as connection:
            doomed = _new_project(connection, "doomed")
            kept = _new_project(connection, "kept")
            for project_id in (doomed, doomed, kept, None):
                connection.execute(
                    text("INSERT INTO events (type, actor, project_id) VALUES ('a.b.c', 's', :p)"),
                    {"p": project_id},
                )
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM projects WHERE slug = 'doomed'"))
            remaining = (
                connection.execute(text("SELECT project_id FROM events ORDER BY id"))
                .scalars()
                .all()
            )
        assert remaining == [kept, None]
    finally:
        engine.dispose()


def test_retention_setting_allows_delete_only_inside_its_transaction(
    migrated_db_url: str,
) -> None:
    engine = create_engine(migrated_db_url)
    try:
        with engine.begin() as connection:
            _insert_event(connection)
            _insert_event(connection)
        with engine.begin() as connection:
            connection.execute(text("SET LOCAL agentos.events_retention = 'on'"))
            result = connection.execute(
                text("DELETE FROM events WHERE id = (SELECT min(id) FROM events)")
            )
            assert result.rowcount == 1
        with pytest.raises(DBAPIError) as raised, engine.begin() as connection:
            connection.execute(text("DELETE FROM events"))
        assert isinstance(raised.value.orig, errors.RestrictViolation)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM events")).scalar_one() == 1
    finally:
        engine.dispose()


def test_event_id_is_sequence_backed(migrated_db_url: str) -> None:
    assert _scalars(
        migrated_db_url,
        "SELECT pg_get_serial_sequence('events', 'id')",
    ) == ["public.events_id_seq"]
