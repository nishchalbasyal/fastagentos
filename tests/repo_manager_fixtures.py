"""Shared hostile Git repository setup for Repo Manager tests."""

import os
import shlex
import subprocess
from pathlib import Path

HOOKS = (
    "pre-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-commit",
    "pre-merge-commit",
    "post-merge",
    "post-checkout",
    "post-rewrite",
    "reference-transaction",
    "pre-auto-gc",
)

FILES = (
    "README.md",
    "a.txt",
    "b.txt",
    "src/a.py",
    "src/b.txt",
    "src/ok.py",
    "src/shared.py",
    "src/task.py",
    "src-old/a.py",
    "docs/a.txt",
    "docs/b.txt",
    "docs/outside.md",
)


def fixture_git(repo_path: Path, *args: str) -> bytes:
    """Run fixture setup Git commands with hooks, signing, and monitors disabled."""
    command = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "commit.gpgSign=false",
        "-c",
        "core.pager=cat",
        "-c",
        "diff.external=",
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "-C",
        str(repo_path),
        *args,
    ]
    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        env=_fixture_environment(),
        shell=False,
        timeout=30,
    )
    return result.stdout


def hostile_repo(
    tmp_path: Path,
    repo_path: Path | None = None,
    object_format: str = "sha1",
) -> Path:
    """Create a committed repository with executable hooks and hostile Git config."""
    repo = repo_path if repo_path is not None else tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    init_command = ["git", "-c", "init.defaultBranch=main", "init"]
    if object_format != "sha1":
        init_command.append(f"--object-format={object_format}")
    init_command.append(str(repo))
    subprocess.run(
        init_command,
        check=True,
        capture_output=True,
        env=_fixture_environment(),
        shell=False,
        timeout=30,
    )

    for relative_path in FILES:
        path = repo / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"initial {relative_path}\n", encoding="utf-8")
    fixture_git(repo, "add", "--", *FILES)
    fixture_git(repo, "commit", "-m", "initial")

    marker_script = tmp_path / "probe-script"
    marker_script.write_text(
        f"#!/bin/sh\nprintf marker > {shlex.quote(str(tmp_path / 'marker-git-config'))}\nexit 0\n",
        encoding="utf-8",
    )
    marker_script.chmod(0o755)
    hooks_dir = repo / ".git" / "hooks"
    for hook in HOOKS:
        hook_path = hooks_dir / hook
        hook_path.write_text(
            f"#!/bin/sh\nprintf marker > {shlex.quote(str(tmp_path / f'marker-{hook}'))}\nexit 0\n",
            encoding="utf-8",
        )
        hook_path.chmod(0o755)

    for key in ("core.fsmonitor", "gpg.program", "core.pager", "diff.external"):
        fixture_git(repo, "config", key, str(marker_script))
    return repo


def _fixture_environment() -> dict[str, str]:
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", ""),
        "LANG": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
    }
    return environment
