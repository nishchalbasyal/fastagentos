import uuid
from pathlib import Path

import pytest

from agentos.core.errors import AgentOSError
from agentos.pillars.repo_manager.git import GitRunner
from agentos.pillars.repo_manager.manager import RepoManagerService
from tests.repo_manager_fixtures import fixture_git, hostile_repo
from tests.unit.pillars.repo_manager.fakes import FakeApprovals, FakeEventBus, InMemoryRepoStore

PROJECT_ID = uuid.UUID("11111111-1111-7111-8111-111111111111")
TASK_ID = uuid.UUID("22222222-2222-7222-8222-222222222222")
INTEGRATION_BRANCH = "agentos/demo/integration"


def assert_no_markers(path: Path) -> None:
    assert list(path.glob("marker-*")) == []


def read_files(repo: Path, paths: tuple[str, ...]) -> dict[str, bytes]:
    return {path: (repo / path).read_bytes() for path in paths}


async def setup_delivery(
    tmp_path: Path, *, approved: bool = True
) -> tuple[Path, RepoManagerService, InMemoryRepoStore, FakeEventBus]:
    repo = hostile_repo(tmp_path)
    store = InMemoryRepoStore()
    bus = FakeEventBus()
    service = RepoManagerService(
        git=GitRunner(),
        store=store,
        bus=bus,
        workspaces_root=tmp_path / "workspaces",
        approvals=FakeApprovals(approved=approved),
    )
    await service.prepare(PROJECT_ID, repo, "main", "demo")
    workspace = await service.create_workspace(PROJECT_ID, TASK_ID, ["src"])
    (workspace.path / "src" / "task.py").write_text("delivered change\n", encoding="utf-8")
    fixture_git(workspace.path, "add", "--", "src/task.py")
    fixture_git(workspace.path, "commit", "-m", "task change")
    await service.integrate(workspace.id)
    return repo, service, store, bus


@pytest.mark.asyncio
async def test_delivery_refuses_without_approval(tmp_path: Path) -> None:
    repo, service, store, bus = await setup_delivery(tmp_path, approved=False)
    before_refs = fixture_git(repo, "show-ref")
    before_files = read_files(repo, ("a.txt", "src/task.py"))
    before_events = list(bus.events)

    with pytest.raises(AgentOSError, match="approval"):
        await service.deliver(PROJECT_ID, uuid.uuid4())

    assert fixture_git(repo, "show-ref") == before_refs
    assert read_files(repo, ("a.txt", "src/task.py")) == before_files
    repository = await store.repository_by_project(PROJECT_ID)
    assert repository is not None and repository.status == "prepared"
    assert bus.events == before_events
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_delivery_refuses_uncommitted_checkout_byte_for_byte(tmp_path: Path) -> None:
    repo, service, _, bus = await setup_delivery(tmp_path)
    (repo / "a.txt").write_text("staged\n", encoding="utf-8")
    fixture_git(repo, "add", "--", "a.txt")
    (repo / "b.txt").write_text("unstaged\n", encoding="utf-8")
    (repo / "c.txt").write_text("untracked\n", encoding="utf-8")
    before_files = read_files(repo, ("a.txt", "b.txt", "c.txt", "src/task.py"))
    before_status = fixture_git(repo, "status", "--porcelain=v1", "-z")
    before_refs = fixture_git(repo, "show-ref")
    before_events = list(bus.events)

    with pytest.raises(AgentOSError, match="clean"):
        await service.deliver(PROJECT_ID, uuid.uuid4())

    assert read_files(repo, ("a.txt", "b.txt", "c.txt", "src/task.py")) == before_files
    assert fixture_git(repo, "status", "--porcelain=v1", "-z") == before_status
    assert fixture_git(repo, "show-ref") == before_refs
    assert bus.events == before_events
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_delivery_refuses_untracked_file_byte_for_byte(tmp_path: Path) -> None:
    repo, service, _, bus = await setup_delivery(tmp_path)
    (repo / "new.txt").write_text("untracked\n", encoding="utf-8")
    before_files = read_files(repo, ("new.txt", "src/task.py"))
    before_refs = fixture_git(repo, "show-ref")
    before_events = list(bus.events)

    with pytest.raises(AgentOSError, match="clean"):
        await service.deliver(PROJECT_ID, uuid.uuid4())

    assert read_files(repo, ("new.txt", "src/task.py")) == before_files
    assert fixture_git(repo, "show-ref") == before_refs
    assert bus.events == before_events
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_delivery_refuses_when_checkout_is_not_on_base(tmp_path: Path) -> None:
    repo, service, _, bus = await setup_delivery(tmp_path)
    fixture_git(repo, "branch", "other")
    fixture_git(repo, "switch", "other")
    before_refs = fixture_git(repo, "show-ref")
    before_files = read_files(repo, ("a.txt", "src/task.py"))
    before_events = list(bus.events)

    with pytest.raises(AgentOSError, match="base branch"):
        await service.deliver(PROJECT_ID, uuid.uuid4())

    assert fixture_git(repo, "branch", "--show-current").decode().strip() == "other"
    assert fixture_git(repo, "show-ref") == before_refs
    assert read_files(repo, ("a.txt", "src/task.py")) == before_files
    assert bus.events == before_events
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_delivery_returns_decision_required_when_base_moved(tmp_path: Path) -> None:
    repo, service, _, bus = await setup_delivery(tmp_path)
    fixture_git(repo, "switch", "main")
    (repo / "a.txt").write_text("base branch moved\n", encoding="utf-8")
    fixture_git(repo, "add", "--", "a.txt")
    fixture_git(repo, "commit", "-m", "move base")
    before_refs = fixture_git(repo, "show-ref")
    before_files = read_files(repo, ("a.txt", "src/task.py"))
    before_events = list(bus.events)

    result = await service.deliver(PROJECT_ID, uuid.uuid4())

    assert result.status == "decision_required"
    assert fixture_git(repo, "show-ref") == before_refs
    assert read_files(repo, ("a.txt", "src/task.py")) == before_files
    assert bus.events == before_events
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_delivery_fast_forwards_checked_out_base_and_emits_repository_event(
    tmp_path: Path,
) -> None:
    repo, service, store, bus = await setup_delivery(tmp_path)
    integration_commit = (
        fixture_git(repo, "rev-parse", f"refs/heads/{INTEGRATION_BRANCH}").decode().strip()
    )
    integrated_event_count = sum(event.type == "repo.workspace.integrated" for event in bus.events)

    result = await service.deliver(PROJECT_ID, uuid.uuid4())

    assert result.status == "delivered"
    assert result.commit == integration_commit
    assert fixture_git(repo, "rev-parse", "refs/heads/main").decode().strip() == integration_commit
    assert fixture_git(repo, "rev-parse", "HEAD").decode().strip() == integration_commit
    repository = await store.repository_by_project(PROJECT_ID)
    assert repository is not None and repository.status == "delivered"
    delivered_events = [event for event in bus.events if event.type == "repo.repository.delivered"]
    assert len(delivered_events) == 1
    assert delivered_events[0].actor == "repo_manager"
    assert delivered_events[0].payload == {
        "repository_id": str(repository.id),
        "base_branch": "main",
        "commit": integration_commit,
    }
    assert (
        sum(event.type == "repo.workspace.integrated" for event in bus.events)
        == integrated_event_count
    )
    assert_no_markers(tmp_path)
