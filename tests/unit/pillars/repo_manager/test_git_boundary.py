import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from tests.repo_manager_fixtures import HOOKS, fixture_git, hostile_repo


def test_runner_ignores_inherited_git_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import agentos.pillars.repo_manager.git as git_module

    repo = hostile_repo(tmp_path)
    calls: list[dict[str, str]] = []
    original_run = subprocess.run

    def capture_run(
        args: Sequence[str],
        *,
        check: bool,
        capture_output: bool,
        cwd: Path | None,
        env: Mapping[str, str],
        shell: bool,
        timeout: float,
    ) -> CompletedProcess[bytes]:
        calls.append(dict(env))
        return original_run(
            args,
            check=check,
            capture_output=capture_output,
            cwd=cwd,
            env=env,
            shell=shell,
            timeout=timeout,
        )

    monkeypatch.setenv("GIT_DIR", "/nonexistent")
    monkeypatch.setattr("agentos.pillars.repo_manager.git.subprocess.run", capture_run)

    output = git_module.GitRunner().run(
        repo,
        ["rev-parse", "--show-toplevel"],
        environment={"GIT_DIR": "/also-nonexistent"},
    )

    assert Path(output.decode().strip()) == repo.resolve()
    assert calls
    assert all("GIT_DIR" not in environment for environment in calls)
    assert list(tmp_path.glob("marker-*")) == []


@pytest.mark.parametrize("branch", ["--upload-pack=x", "-b"])
def test_option_like_branch_name_is_rejected(tmp_path: Path, branch: str) -> None:
    from agentos.pillars.repo_manager.git import validate_base_branch_name

    repo = hostile_repo(tmp_path)
    before = fixture_git(repo, "show-ref")

    with pytest.raises(ValueError):
        validate_base_branch_name(branch)

    assert fixture_git(repo, "show-ref") == before
    assert list(tmp_path.glob("marker-*")) == []


@pytest.mark.parametrize("path", [":(exclude)src", ":!src"])
def test_pathspec_magic_write_path_is_rejected(tmp_path: Path, path: str) -> None:
    from agentos.pillars.repo_manager.git import validate_write_paths

    repo = hostile_repo(tmp_path)
    before = fixture_git(repo, "show-ref")

    with pytest.raises(ValueError):
        validate_write_paths([path])

    assert fixture_git(repo, "show-ref") == before
    assert list(tmp_path.glob("marker-*")) == []


def test_paths_with_space_and_newline_are_reported_exactly(tmp_path: Path) -> None:
    from agentos.pillars.repo_manager.git import GitRunner

    repo = hostile_repo(tmp_path)
    for relative_path in ("dir/with space.txt", "line\nbreak.txt"):
        path = repo / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("changed\n", encoding="utf-8")
    fixture_git(repo, "add", "--", "dir/with space.txt", "line\nbreak.txt")

    paths = GitRunner().diff_paths(repo)

    assert paths == ["dir/with space.txt", "line\nbreak.txt"]
    assert list(tmp_path.glob("marker-*")) == []


def test_hostile_repo_fixture_installs_all_markers(tmp_path: Path) -> None:
    repo = hostile_repo(tmp_path)
    hooks_dir = repo / ".git" / "hooks"

    assert all(
        (hooks_dir / hook).is_file() and (hooks_dir / hook).stat().st_mode & 0o111 for hook in HOOKS
    )
    config = (repo / ".git" / "config").read_text(encoding="utf-8")
    assert all(
        f"{key} = {tmp_path / 'probe-script'}" in config
        for key in ("fsmonitor", "program", "pager", "external")
    )
    assert list(tmp_path.glob("marker-*")) == []
