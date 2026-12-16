"""Link revision 0005: the foreign keys between the M2.2-M2.4 tables (ADR 0013)."""

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from tests.integration.conftest import _REPO_ROOT

_LINK = "0005"


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


def _session_foreign_keys(url: str) -> dict[str, tuple[str, str]]:
    """Return {column: (referenced table, ON DELETE action code)} for sessions' foreign keys."""
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT a.attname, c.confrelid::regclass::text, c.confdeltype "
                    "FROM pg_constraint c "
                    "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
                    "WHERE c.contype = 'f' AND c.conrelid = 'sessions'::regclass"
                )
            )
            return {str(row[0]): (str(row[1]), str(row[2])) for row in rows}
    finally:
        engine.dispose()


def test_link_revision_follows_m24() -> None:
    revision = ScriptDirectory.from_config(_config("postgresql://unused")).get_revision(_LINK)
    assert revision is not None
    assert revision.down_revision == "0004"


def test_link_revision_adds_session_foreign_keys_with_set_null(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), _LINK)

    # confdeltype: 'c' = CASCADE, 'n' = SET NULL.
    assert _session_foreign_keys(fresh_db_url) == {
        "project_id": ("projects", "c"),
        "agent_instance_id": ("agent_instances", "n"),
        "workspace_id": ("workspaces", "n"),
    }


def test_link_revision_downgrade_removes_only_its_foreign_keys(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), _LINK)
    command.downgrade(_config(fresh_db_url), "0004")

    assert _session_foreign_keys(fresh_db_url) == {"project_id": ("projects", "c")}
