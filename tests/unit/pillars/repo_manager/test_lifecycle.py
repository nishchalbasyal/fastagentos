import os
import uuid
from pathlib import Path

import pytest

from agentos.core.ids import UuidV7Generator
from agentos.pillars.repo_manager.git import GitRunner
from agentos.pillars.repo_manager.manager import RepoManagerService
from tests.repo_manager_fixtures import fixture_git, hostile_repo
from tests.unit.pillars.repo_manager.fakes import (
    FakeApprovals,
    FakeEventBus,
    InMemoryRepoStore,
)

PROJECT_ID = uuid.UUID("11111111-1111-7111-8111-111111111111")


def assert_no_markers(path: Path) -> None:
    assert list(path.glob("marker-*")) == []


def path_exists(path: Path) -> bool:
    return path.exists()


def make_service(
    tmp_path: Path,
    *,
    store: InMemoryRepoStore | None = None,
    git: GitRunner | None = None,
    workspaces_root: Path | None = None,
) -> RepoManagerService:
    return RepoManagerService(
        git=GitRunner() if git is None else git,
        store=InMemoryRepoStore() if store is None else store,
        bus=FakeEventBus(),
        workspaces_root=tmp_path / "workspaces" if workspaces_root is None else workspaces_root,
        approvals=FakeApprovals(),
    )


@pytest.mark.asyncio
async def test_inspect_reports_dirty_files_and_prepare_preserves_them(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    (repo / "a.txt").write_text("staged change\n", encoding="utf-8")
    fixture_git(repo, "add", "--", "a.txt")
    (repo / "b.txt").write_text("unstaged change\n", encoding="utf-8")
    (repo / "c.txt").write_text("untracked\n", encoding="utf-8")
    before = fixture_git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    service = make_service(tmp_path)

    inspection = await service.inspect(repo, "main")
    with pytest.raises(ValueError):
        await service.prepare(PROJECT_ID, repo, "main", "demo-project")

    after = fixture_git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    assert inspection.dirty == {
        "staged": ["a.txt"],
        "unstaged": ["b.txt"],
        "untracked": ["c.txt"],
    }
    assert after == before
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_inspect_rejects_path_below_repository_top(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    nested = repo / "nested"
    nested.mkdir()
    service = make_service(tmp_path)

    with pytest.raises(ValueError, match="top-level"):
        await service.inspect(nested, "main")

    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_inspect_rejects_repository_inside_workspaces_root(tmp_path: Path) -> None:
    workspaces_root = tmp_path / "workspaces"
    repo = hostile_repo(tmp_path, repo_path=workspaces_root / "repo")
    service = make_service(tmp_path, workspaces_root=workspaces_root)

    with pytest.raises(ValueError, match="workspaces"):
        await service.inspect(repo, "main")

    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_inspect_rejects_sha256_repository(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path, object_format="sha256")
    service = make_service(tmp_path)

    with pytest.raises(ValueError, match="SHA-256"):
        await service.inspect(repo, "main")

    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_inspect_rejects_git_older_than_2_38(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    shim_dir = tmp_path / "shim"
    shim_dir.mkdir()
    git_shim = shim_dir / "git"
    git_shim.write_text("#!/bin/sh\nprintf 'git version 2.37.9\\n'\n", encoding="utf-8")
    git_shim.chmod(0o755)
    git = GitRunner(environment={"PATH": f"{shim_dir}{os.pathsep}{os.environ['PATH']}"})
    service = make_service(tmp_path, git=git)

    with pytest.raises(ValueError, match=r"2\.38.*2\.37\.9"):
        await service.inspect(repo, "main")

    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_prepare_creates_integration_branch_from_base(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    base_commit = fixture_git(repo, "rev-parse", "refs/heads/main").decode().strip()
    service = make_service(tmp_path)

    repository = await service.prepare(PROJECT_ID, repo, "main", "demo-project")

    assert repository.integration_branch == "agentos/demo-project/integration"
    assert (
        fixture_git(repo, "rev-parse", "refs/heads/agentos/demo-project/integration")
        .decode()
        .strip()
        == base_commit
    )
    assert fixture_git(repo, "branch", "--show-current").decode().strip() == "main"
    assert fixture_git(repo, "rev-parse", "HEAD").decode().strip() == base_commit
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_prepare_validates_slug_before_git_mutation(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    before_refs = fixture_git(repo, "show-ref")
    before_status = fixture_git(repo, "status", "--porcelain=v1", "-z")
    service = make_service(tmp_path)

    for slug in ("", "-bad", "Upper", "a" * 64):
        with pytest.raises(ValueError, match="slug"):
            await service.prepare(PROJECT_ID, repo, "main", slug)

    assert fixture_git(repo, "show-ref") == before_refs
    assert fixture_git(repo, "status", "--porcelain=v1", "-z") == before_status
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_create_workspace_uses_injected_root_and_integration_head(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    root = tmp_path / "dedicated-workspaces"
    service = make_service(tmp_path, workspaces_root=root)
    repository = await service.prepare(PROJECT_ID, repo, "main", "demo")
    task_id = uuid.UUID("22222222-2222-7222-8222-222222222222")
    integration_head = (
        fixture_git(repo, "rev-parse", f"refs/heads/{repository.integration_branch}")
        .decode()
        .strip()
    )

    workspace = await service.create_workspace(PROJECT_ID, task_id, ["src", "README.md"])

    assert workspace.path == root / str(PROJECT_ID) / str(task_id)
    assert workspace.branch == f"agentos/demo/task-{task_id.hex[-12:]}"
    assert workspace.base_commit == integration_head
    assert fixture_git(workspace.path, "rev-parse", "HEAD").decode().strip() == integration_head
    assert (
        fixture_git(workspace.path, "symbolic-ref", "--short", "HEAD").decode().strip()
        == workspace.branch
    )
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_task_ids_from_frozen_uuidv7_clock_make_distinct_branches(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    service = make_service(tmp_path)
    await service.prepare(PROJECT_ID, repo, "main", "demo")
    generator = UuidV7Generator(now_ms=lambda: 1_765_000_000_000)
    task_ids = (generator(), generator())

    workspaces = [
        await service.create_workspace(PROJECT_ID, task_id, ["src"]) for task_id in task_ids
    ]

    assert workspaces[0].branch == f"agentos/demo/task-{task_ids[0].hex[-12:]}"
    assert workspaces[1].branch == f"agentos/demo/task-{task_ids[1].hex[-12:]}"
    assert workspaces[0].branch != workspaces[1].branch
    assert workspaces[0].base_commit == workspaces[1].base_commit
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_create_workspace_refuses_existing_task_branch(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    service = make_service(tmp_path)
    repository = await service.prepare(PROJECT_ID, repo, "main", "demo")
    task_id = uuid.UUID("33333333-3333-7333-8333-333333333333")
    branch = f"agentos/demo/task-{task_id.hex[-12:]}"
    fixture_git(repo, "branch", branch, f"refs/heads/{repository.integration_branch}")

    with pytest.raises(ValueError, match="already exists"):
        await service.create_workspace(PROJECT_ID, task_id, ["src"])

    assert not path_exists(tmp_path / "workspaces" / str(PROJECT_ID) / str(task_id))
    assert_no_markers(tmp_path)


def test_write_paths_accept_exact_file_and_directory_prefix() -> None:
    from agentos.pillars.repo_manager.git import path_is_within_scope

    assert path_is_within_scope("src/a.py", ["src", "README.md"])
    assert path_is_within_scope("README.md", ["src", "README.md"])
    assert not path_is_within_scope("src-old/a.py", ["src", "README.md"])


@pytest.mark.parametrize(
    "path",
    ["", ".", "/tmp/a", "../a", "src/../a", "src\\a", "src\x00a", ":src", "*.py"],
)
def test_write_paths_reject_unsafe_syntax(tmp_path: Path, path: str) -> None:
    from agentos.pillars.repo_manager.git import validate_write_paths

    repo = hostile_repo(tmp_path)
    before_refs = fixture_git(repo, "show-ref")

    with pytest.raises(ValueError):
        validate_write_paths([path])

    assert fixture_git(repo, "show-ref") == before_refs
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_create_workspace_second_attempt_after_conflict(tmp_path: Path) -> None:
    from dataclasses import replace

    repo = hostile_repo(tmp_path)
    store = InMemoryRepoStore()
    service = make_service(tmp_path, store=store)
    await service.prepare(PROJECT_ID, repo, "main", "demo")
    task_id = uuid.UUID("44444444-4444-7444-8444-444444444444")
    first = await service.create_workspace(PROJECT_ID, task_id, ["src"])
    store.workspaces[first.id] = replace(first, status="conflicted")

    second = await service.create_workspace(PROJECT_ID, task_id, ["src"])

    assert second.id != first.id
    assert second.branch == f"agentos/demo/task-{task_id.hex[-12:]}-2"
    assert second.path == tmp_path / "workspaces" / str(PROJECT_ID) / f"{task_id}-2"
    assert first.path.exists() and second.path.exists()
    assert second.base_commit == first.base_commit
    assert (
        fixture_git(second.path, "symbolic-ref", "--short", "HEAD").decode().strip()
        == second.branch
    )
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_create_workspace_refuses_second_attempt_while_one_is_active(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    service = make_service(tmp_path)
    await service.prepare(PROJECT_ID, repo, "main", "demo")
    task_id = uuid.UUID("55555555-5555-7555-8555-555555555555")
    await service.create_workspace(PROJECT_ID, task_id, ["src"])

    with pytest.raises(ValueError, match="active Workspace"):
        await service.create_workspace(PROJECT_ID, task_id, ["src"])

    assert_no_markers(tmp_path)
