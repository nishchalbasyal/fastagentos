import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from agentos.infrastructure.events.bus import EventBus, EventTransaction
from agentos.infrastructure.events.model import Event, StoredEvent
from agentos.infrastructure.storage.postgres.models import (
    EventRow,
    ProjectRow,
    RepositoryRow,
    WorkspaceRow,
)
from agentos.pillars.repo_manager.git import GitRunner
from agentos.pillars.repo_manager.manager import RepoManagerService
from agentos.pillars.repo_manager.postgres import PostgresRepoStore
from tests.repo_manager_fixtures import fixture_git, hostile_repo
from tests.unit.pillars.repo_manager.fakes import FakeApprovals

_REPO_ROOT = Path(__file__).resolve().parents[4]


def assert_no_markers(path: Path) -> None:
    assert list(path.glob("marker-*")) == []


@pytest.mark.asyncio
async def test_snapshot_state_and_event_commit_atomically(
    fresh_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = fresh_db_url
    command.upgrade(config, "0004")
    engine = create_async_engine(fresh_db_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = uuid.uuid4()
    try:
        async with session_factory() as session, session.begin():
            session.add(
                ProjectRow(
                    id=project_id,
                    name="test",
                    slug=f"test-{project_id.hex[:8]}",
                    goal="test",
                    repo_path="/unused",
                    base_branch="main",
                    budget_usd=Decimal("5"),
                    spent_usd=Decimal("0"),
                )
            )

        repo = hostile_repo(tmp_path)
        manager = RepoManagerService(
            git=GitRunner(),
            store=PostgresRepoStore(session_factory),
            bus=EventBus(session_factory),
            workspaces_root=tmp_path / "workspaces",
            approvals=FakeApprovals(),
        )
        await manager.prepare(project_id, repo, "main", "atomic")
        workspace = await manager.create_workspace(project_id, uuid.uuid4(), ["src"])
        (workspace.path / "src" / "a.py").write_text("atomic change\n", encoding="utf-8")

        async def fail_record(transaction: EventTransaction, event: Event) -> StoredEvent:
            raise RuntimeError("event record failure")

        monkeypatch.setattr(EventTransaction, "record", fail_record)
        with pytest.raises(RuntimeError, match="event record failure"):
            await manager.snapshot(workspace.id, "checkpoint")

        async with session_factory() as session:
            stored_workspace = await session.get(WorkspaceRow, workspace.id)
            events = (
                (
                    await session.execute(
                        select(EventRow).where(EventRow.type == "repo.workspace.snapshotted")
                    )
                )
                .scalars()
                .all()
            )

        assert stored_workspace is not None and stored_workspace.head_commit is None
        assert events == []
        assert_no_markers(tmp_path)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_integrate_state_and_event_persist_together(
    fresh_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = fresh_db_url
    command.upgrade(config, "0004")
    engine = create_async_engine(fresh_db_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = uuid.uuid4()
    try:
        async with session_factory() as session, session.begin():
            session.add(
                ProjectRow(
                    id=project_id,
                    name="test",
                    slug=f"test-{project_id.hex[:8]}",
                    goal="test",
                    repo_path="/unused",
                    base_branch="main",
                    budget_usd=Decimal("5"),
                    spent_usd=Decimal("0"),
                )
            )

        repo = hostile_repo(tmp_path)
        manager = RepoManagerService(
            git=GitRunner(),
            store=PostgresRepoStore(session_factory),
            bus=EventBus(session_factory),
            workspaces_root=tmp_path / "workspaces",
            approvals=FakeApprovals(),
        )
        await manager.prepare(project_id, repo, "main", "atomic")
        workspace = await manager.create_workspace(project_id, uuid.uuid4(), ["src"])
        (workspace.path / "src" / "task.py").write_text("integrate\n", encoding="utf-8")
        fixture_git(workspace.path, "add", "--", "src/task.py")
        fixture_git(workspace.path, "commit", "-m", "task change")

        async def fail_record(transaction: EventTransaction, event: Event) -> StoredEvent:
            raise RuntimeError("event record failure")

        monkeypatch.setattr(EventTransaction, "record", fail_record)
        with pytest.raises(RuntimeError, match="event record failure"):
            await manager.integrate(workspace.id)

        async with session_factory() as session:
            stored_workspace = await session.get(WorkspaceRow, workspace.id)
            events = (
                (
                    await session.execute(
                        select(EventRow).where(EventRow.type == "repo.workspace.integrated")
                    )
                )
                .scalars()
                .all()
            )

        assert stored_workspace is not None and stored_workspace.status == "active"
        assert events == []
        assert_no_markers(tmp_path)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_remove_workspace_status_and_event_persist(fresh_db_url: str, tmp_path: Path) -> None:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = fresh_db_url
    command.upgrade(config, "0004")
    engine = create_async_engine(fresh_db_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = uuid.uuid4()
    try:
        async with session_factory() as session, session.begin():
            session.add(
                ProjectRow(
                    id=project_id,
                    name="test",
                    slug=f"test-{project_id.hex[:8]}",
                    goal="test",
                    repo_path="/unused",
                    base_branch="main",
                    budget_usd=Decimal("5"),
                    spent_usd=Decimal("0"),
                )
            )

        repo = hostile_repo(tmp_path)
        manager = RepoManagerService(
            git=GitRunner(),
            store=PostgresRepoStore(session_factory),
            bus=EventBus(session_factory),
            workspaces_root=tmp_path / "workspaces",
            approvals=FakeApprovals(),
        )
        await manager.prepare(project_id, repo, "main", "remove")
        workspace = await manager.create_workspace(project_id, uuid.uuid4(), ["src"])

        removed = await manager.remove_workspace(workspace.id)

        async with session_factory() as session:
            stored_workspace = await session.get(WorkspaceRow, workspace.id)
            events = (
                (
                    await session.execute(
                        select(EventRow).where(EventRow.type == "repo.workspace.removed")
                    )
                )
                .scalars()
                .all()
            )

        assert removed.status == "removed"
        assert stored_workspace is not None and stored_workspace.status == "removed"
        assert stored_workspace.removed_at is not None
        assert len(events) == 1
        assert events[0].actor == "repo_manager"
        assert events[0].payload == {
            "workspace_id": str(workspace.id),
            "branch": workspace.branch,
            "head_commit": None,
        }
        assert_no_markers(tmp_path)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_delivery_status_and_repository_event_persist(
    fresh_db_url: str, tmp_path: Path
) -> None:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = fresh_db_url
    command.upgrade(config, "0004")
    engine = create_async_engine(fresh_db_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = uuid.uuid4()
    try:
        async with session_factory() as session, session.begin():
            session.add(
                ProjectRow(
                    id=project_id,
                    name="test",
                    slug=f"test-{project_id.hex[:8]}",
                    goal="test",
                    repo_path="/unused",
                    base_branch="main",
                    budget_usd=Decimal("5"),
                    spent_usd=Decimal("0"),
                )
            )

        repo = hostile_repo(tmp_path)
        manager = RepoManagerService(
            git=GitRunner(),
            store=PostgresRepoStore(session_factory),
            bus=EventBus(session_factory),
            workspaces_root=tmp_path / "workspaces",
            approvals=FakeApprovals(approved=True),
        )
        repository = await manager.prepare(project_id, repo, "main", "delivery")
        fixture_git(repo, "switch", "agentos/delivery/integration")
        (repo / "src" / "a.py").write_text("delivered\n", encoding="utf-8")
        fixture_git(repo, "add", "--", "src/a.py")
        fixture_git(repo, "commit", "-m", "integration change")
        fixture_git(repo, "switch", "main")

        result = await manager.deliver(project_id, uuid.uuid4())

        async with session_factory() as session:
            stored_repository = await session.get(RepositoryRow, repository.id)
            events = (
                (
                    await session.execute(
                        select(EventRow).where(EventRow.type == "repo.repository.delivered")
                    )
                )
                .scalars()
                .all()
            )

        assert result.status == "delivered"
        assert stored_repository is not None and stored_repository.status == "delivered"
        assert len(events) == 1
        assert events[0].actor == "repo_manager"
        assert events[0].payload == {
            "repository_id": str(repository.id),
            "base_branch": "main",
            "commit": result.commit,
        }
        assert_no_markers(tmp_path)
    finally:
        await engine.dispose()
