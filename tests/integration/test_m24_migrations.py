"""M2.4 migration shape and ancestry tests."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _config(database_url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = database_url
    return config


def test_m24_upgrade_creates_repository_tables(fresh_db_url: str) -> None:
    config = _config(fresh_db_url)
    command.upgrade(config, "0004")
    engine = create_engine(fresh_db_url)
    try:
        table_names = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert {"repositories", "workspaces"} <= table_names
    # Later revisions (0005 onward) may follow; the database is at M2.4's own revision.
    engine = create_engine(fresh_db_url)
    try:
        with engine.connect() as connection:
            current = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
    finally:
        engine.dispose()
    assert current == "0004"


def test_m24_revision_follows_m23() -> None:
    script = ScriptDirectory.from_config(_config("postgresql://unused"))
    revision = script.get_revision("0004")

    assert revision is not None
    assert revision.down_revision == "0003"
    assert "0001" in {item.revision for item in script.walk_revisions("base", "0004")}


def test_workspaces_task_id_is_nullable_without_foreign_key_at_0004(
    fresh_db_url: str,
) -> None:
    command.upgrade(_config(fresh_db_url), "0004")
    engine = create_engine(fresh_db_url)
    try:
        inspector = inspect(engine)
        columns = {column["name"]: column for column in inspector.get_columns("workspaces")}
        foreign_keys = inspector.get_foreign_keys("workspaces")
    finally:
        engine.dispose()

    assert str(columns["task_id"]["type"]) == "UUID"
    assert columns["task_id"]["nullable"] is True
    assert "task_id" not in {
        column for foreign_key in foreign_keys for column in foreign_key["constrained_columns"]
    }
    assert any(
        foreign_key["constrained_columns"] == ["repository_id"]
        and foreign_key["referred_table"] == "repositories"
        for foreign_key in foreign_keys
    )


def test_m24_downgrade_to_base_removes_owned_tables(fresh_db_url: str) -> None:
    config = _config(fresh_db_url)
    command.upgrade(config, "0004")
    command.downgrade(config, "base")
    engine = create_engine(fresh_db_url)
    try:
        table_names = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert table_names == {"alembic_version"}
