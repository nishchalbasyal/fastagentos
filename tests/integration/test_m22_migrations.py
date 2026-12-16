"""M2.2 schema (revision 0002: sessions and checkpoints) against a real PostgreSQL database.

Each test upgrades to "0002", never "head", so the M2.3 and M2.4 revisions chained in later
do not change what is checked here (contract A1).
"""

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.integration.conftest import _REPO_ROOT

_M22 = "0002"


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


def _upgraded(url: str) -> str:
    command.upgrade(_config(url), _M22)
    return url


def _scalars(url: str, sql: str, **params: object) -> list[str]:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return [str(row[0]) for row in connection.execute(text(sql), params)]
    finally:
        engine.dispose()


def _tables(url: str) -> set[str]:
    return set(_scalars(url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))


def test_m22_revision_chain(fresh_db_url: str) -> None:
    revision = ScriptDirectory.from_config(_config(fresh_db_url)).get_revision(_M22)
    assert revision is not None
    assert revision.down_revision == "0001"


def test_m22_upgrade_creates_sessions_and_checkpoints(fresh_db_url: str) -> None:
    assert {"sessions", "checkpoints"} <= _tables(_upgraded(fresh_db_url))


def _columns(url: str, table: str) -> dict[str, tuple[str, bool, str | None]]:
    """Return {column: (type, nullable, default)} as PostgreSQL reports it."""
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT column_name, format_type(atttypid, atttypmod), is_nullable, "
                    "column_default FROM information_schema.columns c "
                    "JOIN pg_attribute a ON a.attrelid = c.table_name::regclass "
                    "AND a.attname = c.column_name "
                    "WHERE c.table_schema = 'public' AND c.table_name = :table"
                ),
                {"table": table},
            )
            return {
                name: (kind, nullable == "YES", default) for name, kind, nullable, default in rows
            }
    finally:
        engine.dispose()


def _index_definitions(url: str, table: str) -> dict[str, str]:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'public' AND tablename = :table"
                ),
                {"table": table},
            )
            return {name: definition for name, definition in rows}
    finally:
        engine.dispose()


def _foreign_keys(url: str, table: str) -> dict[str, tuple[str, str]]:
    """Return {column: (referenced table, on-delete action code)} for single-column FKs."""
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT a.attname, c.confrelid::regclass::text, c.confdeltype "
                    "FROM pg_constraint c JOIN pg_attribute a "
                    "ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
                    "WHERE c.contype = 'f' AND c.conrelid = CAST(:table AS regclass)"
                ),
                {"table": table},
            )
            return {column: (referenced, action) for column, referenced, action in rows}
    finally:
        engine.dispose()


def _rejects(url: str, *statements: str) -> bool:
    """Run the statements in one transaction; True if PostgreSQL rejects them."""
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            try:
                with connection.begin():
                    for statement in statements:
                        connection.execute(text(statement))
            except IntegrityError:
                return True
            return False
    finally:
        engine.dispose()


_PROJECT = "00000000-0000-7000-8000-000000000001"
_SESSION = "00000000-0000-7000-8000-000000000002"
_INSTANCE = "00000000-0000-7000-8000-000000000003"
_INSERT_PROJECT = (
    "INSERT INTO projects (id, name, slug, goal, repo_path, base_branch, budget_usd) "
    f"VALUES ('{_PROJECT}', 'n', 's', 'g', '/r', 'main', 5)"
)


def _insert_session(
    *, session_id: str = _SESSION, role: str = "master", status: str = "starting"
) -> str:
    instance = f"'{_INSTANCE}'" if role == "worker" else "NULL"
    return (
        "INSERT INTO sessions (id, project_id, agent_instance_id, role, status, max_turns, "
        f"budget_usd) VALUES ('{session_id}', '{_PROJECT}', {instance}, '{role}', '{status}', "
        "5, 1)"
    )


def _insert_checkpoint(seq: int, reason: str = "progress", session_id: str = _SESSION) -> str:
    return (
        "INSERT INTO checkpoints (id, session_id, seq, reason, progress, cost_usd, turns) "
        f"VALUES (gen_random_uuid(), '{session_id}', {seq}, '{reason}', '{{}}', 0, 0)"
    )


def test_sessions_columns_constraints_and_indexes(fresh_db_url: str) -> None:
    url = _upgraded(fresh_db_url)
    uuid_null, uuid_required = ("uuid", True, None), ("uuid", False, None)
    counter = ("bigint", False, "0")
    # DATABASE_SCHEMA.md §3.4, `sessions`.
    assert _columns(url, "sessions") == {
        "id": uuid_required,
        "project_id": uuid_required,
        "task_id": uuid_null,
        "agent_instance_id": uuid_null,
        "role": ("text", False, None),
        "status": ("text", False, None),
        "sdk_session_id": ("text", True, None),
        "model": ("text", True, None),
        "max_turns": ("integer", False, None),
        "budget_usd": ("numeric(12,6)", False, None),
        "spent_usd": ("numeric(12,6)", False, "0"),
        "turns": ("integer", False, "0"),
        "input_tokens": counter,
        "output_tokens": counter,
        "cache_read_tokens": counter,
        "cache_write_tokens": counter,
        "grant_id": uuid_null,
        "allocation_id": uuid_null,
        "workspace_id": uuid_null,
        "recovery_count": ("smallint", False, "0"),
        "failure_reason": ("text", True, None),
        "structured_output": ("jsonb", True, None),
        "started_at": ("timestamp with time zone", True, None),
        "ended_at": ("timestamp with time zone", True, None),
        "created_at": ("timestamp with time zone", False, "now()"),
    }

    assert _rejects(url, _INSERT_PROJECT, _insert_session(role="bogus"))
    assert _rejects(url, _INSERT_PROJECT, _insert_session(status="bogus"))
    worker_without_instance = _insert_session(role="worker").replace(f"'{_INSTANCE}'", "NULL")
    assert _rejects(url, _INSERT_PROJECT, worker_without_instance)
    assert not _rejects(url, _INSERT_PROJECT, _insert_session(role="worker"))

    assert _foreign_keys(url, "sessions")["project_id"] == ("projects", "c")  # c = CASCADE

    indexes = _index_definitions(url, "sessions")
    partial = indexes["ix_sessions_status"]
    assert "(status)" in partial and "WHERE" in partial
    for live_status in ("starting", "active", "interrupted"):
        assert f"'{live_status}'" in partial
    assert "(task_id, created_at)" in indexes["ix_sessions_task_id_created_at"]
    assert "(project_id, created_at)" in indexes["ix_sessions_project_id_created_at"]


def test_checkpoints_constraints_and_index(fresh_db_url: str) -> None:
    url = _upgraded(fresh_db_url)
    # DATABASE_SCHEMA.md §3.4, `checkpoints`.
    assert _columns(url, "checkpoints") == {
        "id": ("uuid", False, None),
        "session_id": ("uuid", False, None),
        "seq": ("integer", False, None),
        "reason": ("text", False, None),
        "sdk_session_id": ("text", True, None),
        "transcript_ref": ("text", True, None),
        "snapshot_commit": ("character(40)", True, None),
        "progress": ("jsonb", False, None),
        "cost_usd": ("numeric(12,6)", False, None),
        "turns": ("integer", False, None),
        "created_at": ("timestamp with time zone", False, "now()"),
    }
    assert _foreign_keys(url, "checkpoints") == {"session_id": ("sessions", "c")}

    # Each accepted call commits, so later calls build on the rows already there.
    reasons = ("pre_compact", "progress", "interval", "suspend", "completion", "manual")
    every_reason = [_insert_checkpoint(seq, reason) for seq, reason in enumerate(reasons, 1)]
    assert not _rejects(url, _INSERT_PROJECT, _insert_session(), *every_reason)
    assert _rejects(url, _insert_checkpoint(7, "bogus"))

    assert _rejects(url, _insert_checkpoint(1))  # (session_id, seq) is unique
    other = "00000000-0000-7000-8000-000000000009"
    assert not _rejects(
        url, _insert_session(session_id=other), _insert_checkpoint(1, session_id=other)
    )
    assert "UNIQUE" in _index_definitions(url, "checkpoints")["uq_checkpoints_session_id_seq"]


def test_deleting_a_project_cascades_to_sessions_and_checkpoints(fresh_db_url: str) -> None:
    url = _upgraded(fresh_db_url)
    assert not _rejects(
        url,
        _INSERT_PROJECT,
        _insert_session(),
        _insert_checkpoint(1),
        f"DELETE FROM projects WHERE id = '{_PROJECT}'",
    )
    assert _scalars(url, "SELECT count(*) FROM sessions") == ["0"]
    assert _scalars(url, "SELECT count(*) FROM checkpoints") == ["0"]


def test_deferred_reference_columns_have_no_foreign_keys(fresh_db_url: str) -> None:
    url = _upgraded(fresh_db_url)
    columns = _columns(url, "sessions")
    deferred = ("task_id", "agent_instance_id", "grant_id", "allocation_id", "workspace_id")
    for column in deferred:
        assert columns[column] == ("uuid", True, None), column
    # Listed in ADR 0013: each link is added by the milestone that owns the referenced table.
    assert set(_foreign_keys(url, "sessions")) == {"project_id"}


def test_m22_downgrade_restores_m21_schema(fresh_db_url: str) -> None:
    url = _upgraded(fresh_db_url)
    command.downgrade(_config(url), "0001")
    assert _tables(url) == {"projects", "events", "user_settings", "alembic_version"}
