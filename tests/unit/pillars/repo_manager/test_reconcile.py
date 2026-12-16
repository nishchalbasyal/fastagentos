import shutil
import uuid
from pathlib import Path

import pytest

from agentos.pillars.repo_manager.git import GitError, GitRunner
from agentos.pillars.repo_manager.manager import RepoManagerService
from tests.repo_manager_fixtures import fixture_git, hostile_repo
from tests.unit.pillars.repo_manager.fakes import FakeApprovals, FakeEventBus, InMemoryRepoStore

PROJECT_ID = uuid.UUID("11111111-1111-7111-8111-111111111111")
TASK_ID = uuid.UUID("22222222-2222-7222-8222-222222222222")
INTEGRATION_REF = "refs/heads/agentos/demo/integration"


def assert_no_markers(path: Path) -> None:
    assert list(path.glob("marker-*")) == []


def remove_directory(path: Path) -> None:
    shutil.rmtree(path)


async def setup_workspace(
    tmp_path: Path,
) -> tuple[Path, Path, RepoManagerService, InMemoryRepoStore, FakeEventBus, uuid.UUID]:
    repo = hostile_repo(tmp_path)
    workspaces_root = tmp_path / "workspaces"
    store = InMemoryRepoStore()
    bus = FakeEventBus()
    service = RepoManagerService(
        git=GitRunner(),
        store=store,
        bus=bus,
        workspaces_root=workspaces_root,
        approvals=FakeApprovals(),
    )
    await service.prepare(PROJECT_ID, repo, "main", "demo")
    workspace = await service.create_workspace(PROJECT_ID, TASK_ID, ["src"])
    return repo, workspaces_root, service, store, bus, workspace.id


@pytest.mark.asyncio
async def test_remove_workspace_removes_worktree_and_marks_removed(tmp_path: Path) -> None:
    repo, _, service, store, bus, workspace_id = await setup_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None

    removed = await service.remove_workspace(workspace_id)

    assert not removed.path.exists()
    assert str(removed.path) not in fixture_git(repo, "worktree", "list", "--porcelain").decode()
    saved = await store.workspace(workspace_id)
    assert saved is not None and saved.status == "removed"
    assert fixture_git(repo, "show-ref", "--verify", f"refs/heads/{workspace.branch}")
    assert bus.events[-1].type == "repo.workspace.removed"
    assert bus.events[-1].actor == "repo_manager"
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_remove_workspace_keeps_task_branch(tmp_path: Path) -> None:
    repo, _, service, store, _, workspace_id = await setup_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    (workspace.path / "src" / "task.py").write_text("saved commit\n", encoding="utf-8")
    head = await service.snapshot(workspace_id, "saved commit")
    assert head is not None

    await service.remove_workspace(workspace_id)

    assert fixture_git(repo, "rev-parse", f"refs/heads/{workspace.branch}").decode().strip() == head
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_remove_workspace_preserves_uncommitted_changes(tmp_path: Path) -> None:
    repo, _, service, store, bus, workspace_id = await setup_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    changed_file = workspace.path / "src" / "task.py"
    changed_file.write_text("unsaved change\n", encoding="utf-8")
    task_tip = fixture_git(repo, "rev-parse", f"refs/heads/{workspace.branch}")

    with pytest.raises(GitError):
        await service.remove_workspace(workspace_id)

    saved = await store.workspace(workspace_id)
    assert workspace.path.exists()
    assert changed_file.read_text(encoding="utf-8") == "unsaved change\n"
    assert saved is not None and saved.status == "active"
    assert fixture_git(repo, "rev-parse", f"refs/heads/{workspace.branch}") == task_tip
    assert bus.events == []
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_reconcile_recreates_missing_worktree_at_last_snapshot(
    tmp_path: Path,
) -> None:
    _repo, _, service, store, _, workspace_id = await setup_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    (workspace.path / "src" / "task.py").write_text("snapshot\n", encoding="utf-8")
    commit = await service.snapshot(workspace_id, "checkpoint")
    assert commit is not None
    remove_directory(workspace.path)

    report = await service.reconcile(workspace.repository_id)

    recreated = await store.workspace(workspace_id)
    assert report.recreated_workspaces == (workspace_id,)
    assert recreated is not None and recreated.status == "active"
    assert fixture_git(workspace.path, "rev-parse", "HEAD").decode().strip() == commit
    recreated_branch = fixture_git(workspace.path, "symbolic-ref", "--short", "HEAD")
    assert recreated_branch.decode().strip() == workspace.branch
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_reconcile_prunes_unregistered_worktree_metadata(tmp_path: Path) -> None:
    repo, workspaces_root, service, store, _, workspace_id = await setup_workspace(tmp_path)
    repository = await store.repository_by_project(PROJECT_ID)
    assert repository is not None
    orphan_path = workspaces_root / str(PROJECT_ID) / "orphan"
    orphan_path.parent.mkdir(parents=True, exist_ok=True)
    user_file = repo / "a.txt"
    user_contents = user_file.read_bytes()
    fixture_git(repo, "worktree", "add", "--detach", "--", str(orphan_path), INTEGRATION_REF)

    report = await service.reconcile(repository.id)

    assert report.orphan_worktrees == (orphan_path,)
    assert not orphan_path.exists()
    assert str(orphan_path) not in fixture_git(repo, "worktree", "list", "--porcelain").decode()
    assert user_file.read_bytes() == user_contents
    assert await store.workspace(workspace_id) is not None
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_reconcile_preserves_registered_active_worktree(tmp_path: Path) -> None:
    _repo, _, service, store, _, workspace_id = await setup_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    head = fixture_git(workspace.path, "rev-parse", "HEAD")
    status = fixture_git(workspace.path, "status", "--porcelain=v1", "-z")

    report = await service.reconcile(workspace.repository_id)

    saved = await store.workspace(workspace_id)
    assert report.orphan_worktrees == ()
    assert report.recreated_workspaces == ()
    assert saved == workspace
    assert fixture_git(workspace.path, "rev-parse", "HEAD") == head
    assert fixture_git(workspace.path, "status", "--porcelain=v1", "-z") == status
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_reconcile_deletes_merged_orphan_task_branch(tmp_path: Path) -> None:
    repo, _, service, store, _, workspace_id = await setup_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    orphan_branch = "agentos/demo/task-orphan"
    fixture_git(repo, "branch", orphan_branch, INTEGRATION_REF)

    report = await service.reconcile(workspace.repository_id)

    assert report.deleted_branches == (orphan_branch,)
    assert (
        fixture_git(repo, "for-each-ref", "--format=%(refname)", f"refs/heads/{orphan_branch}")
        == b""
    )
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_reconcile_keeps_unmerged_orphan_task_branch(tmp_path: Path) -> None:
    repo, _, service, store, _, workspace_id = await setup_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    orphan_branch = "agentos/demo/task-orphan"
    fixture_git(repo, "branch", orphan_branch, "refs/heads/main")
    fixture_git(repo, "switch", orphan_branch)
    (repo / "src" / "task.py").write_text("unmerged orphan\n", encoding="utf-8")
    fixture_git(repo, "add", "--", "src/task.py")
    fixture_git(repo, "commit", "-m", "orphan task")
    orphan_commit = fixture_git(repo, "rev-parse", f"refs/heads/{orphan_branch}")

    report = await service.reconcile(workspace.repository_id)

    assert report.kept_branches == (orphan_branch,)
    assert fixture_git(repo, "rev-parse", f"refs/heads/{orphan_branch}") == orphan_commit
    assert_no_markers(tmp_path)
