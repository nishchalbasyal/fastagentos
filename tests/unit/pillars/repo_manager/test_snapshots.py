import uuid
from pathlib import Path

import pytest

from agentos.pillars.repo_manager.git import GitError, GitRunner
from agentos.pillars.repo_manager.manager import RepoManagerService
from tests.repo_manager_fixtures import fixture_git, hostile_repo
from tests.unit.pillars.repo_manager.fakes import FakeApprovals, FakeEventBus, InMemoryRepoStore

PROJECT_ID = uuid.UUID("11111111-1111-7111-8111-111111111111")


def assert_no_markers(path: Path) -> None:
    assert list(path.glob("marker-*")) == []


def write_bytes(path: Path, contents: bytes) -> None:
    path.write_bytes(contents)


def read_bytes(path: Path) -> bytes:
    return path.read_bytes()


async def make_workspace(
    tmp_path: Path, *, first_task: str = "22222222-2222-7222-8222-222222222222"
) -> tuple[Path, RepoManagerService, InMemoryRepoStore, FakeEventBus, uuid.UUID]:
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
    task_id = uuid.UUID(first_task)
    workspace = await service.create_workspace(PROJECT_ID, task_id, ["src"])
    return repo, service, store, bus, workspace.id


@pytest.mark.asyncio
async def test_snapshot_commits_changes_and_persists_head_event(tmp_path: Path) -> None:
    _, service, store, bus, workspace_id = await make_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    (workspace.path / "src" / "a.py").write_text("snapshot change\n", encoding="utf-8")

    commit = await service.snapshot(workspace_id, "checkpoint")

    assert commit is not None and len(commit) == 40
    assert fixture_git(workspace.path, "rev-parse", "HEAD").decode().strip() == commit
    saved = await store.workspace(workspace_id)
    assert saved is not None and saved.head_commit == commit and saved.status == "active"
    assert len(bus.events) == 1
    assert bus.events[0].type == "repo.workspace.snapshotted"
    assert bus.events[0].actor == "repo_manager"
    assert bus.events[0].payload == {
        "workspace_id": str(workspace_id),
        "branch": workspace.branch,
        "commit": commit,
    }
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_snapshot_returns_none_when_worktree_is_clean(tmp_path: Path) -> None:
    _, service, store, bus, workspace_id = await make_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    head_before = fixture_git(workspace.path, "rev-parse", "HEAD")

    result = await service.snapshot(workspace_id, "checkpoint")

    saved = await store.workspace(workspace_id)
    assert result is None
    assert fixture_git(workspace.path, "rev-parse", "HEAD") == head_before
    assert saved is not None and saved.head_commit is None
    assert bus.events == []
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_snapshot_retries_held_index_lock_three_times_then_names_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, service, store, bus, workspace_id = await make_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    (workspace.path / "src" / "a.py").write_text("index lock\n", encoding="utf-8")
    lock_path = Path(
        fixture_git(workspace.path, "rev-parse", "--git-path", "index.lock").decode().strip()
    )
    write_bytes(lock_path, b"held")
    delays: list[float] = []
    monkeypatch.setattr("time.sleep", delays.append)

    with pytest.raises(GitError, match=str(lock_path)):
        await service.snapshot(workspace_id, "checkpoint")

    assert delays == [0.05, 0.1]
    assert read_bytes(lock_path) == b"held"
    assert bus.events == []
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_verify_scope_reports_exact_out_of_scope_paths(tmp_path: Path) -> None:
    _, service, store, bus, workspace_id = await make_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    (workspace.path / "src" / "ok.py").write_text("allowed\n", encoding="utf-8")
    (workspace.path / "docs" / "outside.md").write_text("outside\n", encoding="utf-8")
    await service.snapshot(workspace_id, "checkpoint")

    report = await service.verify_scope(workspace_id)

    assert report.violations == ("docs/outside.md",)
    assert len(bus.events) == 2
    assert bus.events[1].type == "repo.scope.violated"
    assert bus.events[1].actor == "repo_manager"
    assert bus.events[1].payload["paths"] == ["docs/outside.md"]
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_verify_scope_reports_untracked_out_of_scope_file(tmp_path: Path) -> None:
    _, service, store, bus, workspace_id = await make_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    outside_path = workspace.path / "docs" / "new.md"
    outside_path.write_text("untracked outside scope\n", encoding="utf-8")

    report = await service.verify_scope(workspace_id)

    assert report.violations == ("docs/new.md",)
    assert len(bus.events) == 1
    assert bus.events[0].type == "repo.scope.violated"
    assert bus.events[0].payload["paths"] == ["docs/new.md"]
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_scope_check_checks_both_sides_of_rename(tmp_path: Path) -> None:
    _, service, store, _bus, first_id = await make_workspace(tmp_path)
    first = await store.workspace(first_id)
    assert first is not None
    fixture_git(first.path, "mv", "--", "docs/a.txt", "src/a.txt")
    first_report = await service.verify_scope(first_id)

    second_task_id = uuid.UUID("33333333-3333-7333-8333-333333333333")
    second = await service.create_workspace(PROJECT_ID, second_task_id, ["src"])
    fixture_git(second.path, "mv", "-f", "--", "src/b.txt", "docs/b.txt")
    second_report = await service.verify_scope(second.id)

    assert first_report.violations == ("docs/a.txt",)
    assert second_report.violations == ("docs/b.txt",)
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_diff_returns_exact_changed_paths_with_unusual_names(tmp_path: Path) -> None:
    _, service, store, _bus, workspace_id = await make_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    for path in ("dir/with space.txt", "line\nbreak.txt"):
        changed_path = workspace.path / path
        changed_path.parent.mkdir(parents=True, exist_ok=True)
        changed_path.write_text("changed\n", encoding="utf-8")
    fixture_git(workspace.path, "add", "--", "dir/with space.txt", "line\nbreak.txt")

    summary = await service.diff(workspace_id)

    assert summary.paths == ("dir/with space.txt", "line\nbreak.txt")
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_diff_includes_untracked_file_and_contents(tmp_path: Path) -> None:
    _, service, store, _bus, workspace_id = await make_workspace(tmp_path)
    workspace = await store.workspace(workspace_id)
    assert workspace is not None
    new_path = workspace.path / "src" / "new file.py"
    new_path.write_text("untracked diff contents\n", encoding="utf-8")

    summary = await service.diff(workspace_id)

    assert summary.paths == ("src/new file.py",)
    assert b"untracked diff contents" in summary.diff
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_overlapping_changes_identifies_shared_file(tmp_path: Path) -> None:
    _, service, store, _bus, first_id = await make_workspace(tmp_path)
    first = await store.workspace(first_id)
    assert first is not None
    second = await service.create_workspace(
        PROJECT_ID, uuid.UUID("33333333-3333-7333-8333-333333333333"), ["src"]
    )
    (first.path / "src" / "shared.py").write_text("first\n", encoding="utf-8")
    (second.path / "src" / "shared.py").write_text("second\n", encoding="utf-8")

    overlaps = await service.overlapping_changes([first_id, second.id])

    assert len(overlaps) == 1
    assert overlaps[0].path == "src/shared.py"
    assert set(overlaps[0].workspace_ids) == {first_id, second.id}
    assert_no_markers(tmp_path)


@pytest.mark.asyncio
async def test_overlapping_changes_includes_shared_untracked_file(tmp_path: Path) -> None:
    _, service, store, _bus, first_id = await make_workspace(tmp_path)
    first = await store.workspace(first_id)
    assert first is not None
    second_task_id = uuid.UUID("33333333-3333-7333-8333-333333333333")
    second = await service.create_workspace(PROJECT_ID, second_task_id, ["src"])
    (first.path / "src" / "new.py").write_text("first\n", encoding="utf-8")
    (second.path / "src" / "new.py").write_text("second\n", encoding="utf-8")

    overlaps = await service.overlapping_changes([first_id, second.id])

    assert len(overlaps) == 1
    assert overlaps[0].path == "src/new.py"
    assert set(overlaps[0].workspace_ids) == {first_id, second.id}
    assert_no_markers(tmp_path)
