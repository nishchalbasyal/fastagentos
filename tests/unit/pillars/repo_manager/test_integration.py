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
INTEGRATION_REF = "refs/heads/agentos/demo/integration"


def assert_no_markers(path: Path) -> None:
    assert list(path.glob("marker-*")) == []


def write_bytes(path: Path, contents: bytes) -> None:
    path.write_bytes(contents)


def read_bytes(path: Path) -> bytes:
    return path.read_bytes()


async def setup_task(
    tmp_path: Path, *, conflicting: bool = False
) -> tuple[Path, RepoManagerService, InMemoryRepoStore, FakeEventBus, uuid.UUID, str, str]:
    repo = hostile_repo(tmp_path)
    store = InMemoryRepoStore()
    bus = FakeEventBus()
    service = RepoManagerService(
        git=GitRunner(),
        store=store,
        bus=bus,
        workspaces_root=tmp_path / "workspaces",
        approvals=FakeApprovals(),
    )
    await service.prepare(PROJECT_ID, repo, "main", "demo")
    workspace = await service.create_workspace(PROJECT_ID, TASK_ID, ["src"])
    (workspace.path / "src" / ("shared.py" if conflicting else "task.py")).write_text(
        "task change\n", encoding="utf-8"
    )
    fixture_git(workspace.path, "add", "--", "src/shared.py" if conflicting else "src/task.py")
    fixture_git(workspace.path, "commit", "-m", "task change")
    task_commit = fixture_git(workspace.path, "rev-parse", "HEAD").decode().strip()
    if conflicting:
        fixture_git(repo, "switch", "agentos/demo/integration")
        (repo / "src" / "shared.py").write_text("integration change\n", encoding="utf-8")
        fixture_git(repo, "add", "--", "src/shared.py")
        fixture_git(repo, "commit", "-m", "integration change")
    integration_commit = fixture_git(repo, "rev-parse", INTEGRATION_REF).decode().strip()
    return repo, service, store, bus, workspace.id, task_commit, integration_commit


@pytest.mark.asyncio
async def test_integrate_creates_two_parent_merge_commit(tmp_path: Path) -> None:
    repo, service, store, bus, workspace_id, task_commit, old_integration = await setup_task(
        tmp_path
    )

    result = await service.integrate(workspace_id)

    assert result.status == "integrated"
    assert result.commit is not None
    assert fixture_git(repo, "rev-parse", INTEGRATION_REF).decode().strip() == result.commit
    parents = fixture_git(repo, "rev-list", "--parents", "-n", "1", result.commit)
    assert parents.decode().split() == [result.commit, old_integration, task_commit]
    workspace = await store.workspace(workspace_id)
    assert workspace is not None and workspace.status == "integrated"
    assert bus.events[-1].type == "repo.workspace.integrated"
    assert bus.events[-1].actor == "repo_manager"
    assert bus.events[-1].payload == {
        "workspace_id": str(workspace_id),
        "branch": workspace.branch,
        "commit": result.commit,
    }
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_integrate_conflict_preserves_integration_ref_and_tree(tmp_path: Path) -> None:
    repo, service, store, bus, workspace_id, _, _ = await setup_task(tmp_path, conflicting=True)
    ref_before = fixture_git(repo, "rev-parse", INTEGRATION_REF)
    tree_before = fixture_git(repo, "ls-tree", "-r", INTEGRATION_REF)

    result = await service.integrate(workspace_id)

    assert result.status == "conflicted"
    assert result.conflicts == ("src/shared.py",)
    assert fixture_git(repo, "rev-parse", INTEGRATION_REF) == ref_before
    assert fixture_git(repo, "ls-tree", "-r", INTEGRATION_REF) == tree_before
    workspace = await store.workspace(workspace_id)
    assert workspace is not None and workspace.status == "conflicted"
    assert bus.events[-1].type == "repo.workspace.conflicted"
    assert bus.events[-1].actor == "repo_manager"
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_integrate_retries_held_ref_lock_three_times_then_names_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, service, _, bus, workspace_id, _, _ = await setup_task(tmp_path)
    lock_path = Path(
        fixture_git(repo, "rev-parse", "--git-path", "refs/heads/agentos/demo/integration.lock")
        .decode()
        .strip()
    )
    if not lock_path.is_absolute():
        lock_path = repo / lock_path
    write_bytes(lock_path, b"held")
    delays: list[float] = []
    monkeypatch.setattr("time.sleep", delays.append)

    with pytest.raises(AgentOSError, match=str(lock_path)):
        await service.integrate(workspace_id)

    assert delays == [0.05, 0.1]
    assert read_bytes(lock_path) == b"held"
    assert bus.events == []
    assert_no_markers(tmp_path)
