"""Hardened subprocess boundary for all Repo Manager Git operations."""

import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from subprocess import CompletedProcess

from agentos.core.errors import AgentOSError

_ENVIRONMENT_KEYS = frozenset({"PATH", "HOME"})
_REFNAME_PATTERN = re.compile(r"^[^/\x00-\x20\x7f][^\x00-\x20\x7f]*$")
_DISABLED_CONFIG = (
    "core.hooksPath=/dev/null",
    "core.fsmonitor=false",
    "commit.gpgSign=false",
    "tag.gpgSign=false",
    "core.pager=cat",
    "protocol.allow=never",
    "user.name=AgentOS",
    "user.email=agentos@localhost",
)


class GitError(AgentOSError):
    """A Git command failed or exceeded its time limit."""


class GitRunner:
    """Run Git with a clean environment and repository-controlled features disabled."""

    def __init__(self, timeout: float = 30, environment: Mapping[str, str] | None = None) -> None:
        self._timeout = timeout
        self._environment = (
            {}
            if environment is None
            else {key: value for key, value in environment.items() if key in _ENVIRONMENT_KEYS}
        )

    def run(
        self,
        repo_path: Path | None,
        args: Sequence[str],
        *,
        environment: Mapping[str, str] | None = None,
    ) -> bytes:
        result = self.run_process(repo_path, args, environment=environment)
        if result.returncode != 0:
            stderr = os.fsdecode(result.stderr).strip()
            raise GitError(f"Git command failed ({result.returncode}): {stderr}")
        return result.stdout

    def run_process(
        self,
        repo_path: Path | None,
        args: Sequence[str],
        *,
        environment: Mapping[str, str] | None = None,
    ) -> CompletedProcess[bytes]:
        if not args:
            raise ValueError("A Git subcommand is required.")

        env = {key: value for key, value in os.environ.items() if key in _ENVIRONMENT_KEYS}
        env.update(self._environment)
        if environment is not None:
            env.update(
                (key, value) for key, value in environment.items() if key in _ENVIRONMENT_KEYS
            )
        env.update(
            {
                "LANG": "C",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_PAGER": "cat",
                "GIT_EDITOR": "true",
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_LITERAL_PATHSPECS": "1",
            }
        )

        command = ["git"]
        for setting in _DISABLED_CONFIG:
            command.extend(("-c", setting))
        if repo_path is not None:
            command.extend(("-C", str(repo_path)))
        subcommand = args[0]
        command.extend(args)
        if subcommand in {"diff", "show", "log"}:
            command[command.index(subcommand) + 1 : command.index(subcommand) + 1] = [
                "--no-ext-diff",
                "--no-textconv",
            ]

        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                cwd=None if repo_path is None else repo_path,
                env=env,
                shell=False,
                timeout=self._timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise GitError(f"Git command timed out after {self._timeout} seconds.") from exc
        return result

    def diff_paths(self, repo_path: Path) -> list[str]:
        return self.changed_paths(repo_path, "HEAD")

    def changed_paths(self, repo_path: Path, base_ref: str) -> list[str]:
        output = self.run(
            repo_path,
            ["diff", "--name-status", "-z", "--find-renames", base_ref, "--"],
        )
        records = output.split(b"\0")
        paths: list[str] = []
        index = 0
        while index < len(records):
            status = records[index]
            index += 1
            if not status:
                continue
            path_count = 2 if status[:1] in {b"R", b"C"} else 1
            paths.extend(os.fsdecode(path) for path in records[index : index + path_count])
            index += path_count
        paths.extend(self._untracked_paths(repo_path))
        return paths

    def diff_bytes(self, repo_path: Path, base_ref: str) -> bytes:
        patches = [self.run(repo_path, ["diff", "--binary", base_ref, "--"])]
        for path in self._untracked_paths(repo_path):
            result = self.run_process(
                repo_path,
                ["diff", "--no-index", "--binary", "--", "/dev/null", path],
            )
            if result.returncode not in {0, 1}:
                stderr = os.fsdecode(result.stderr).strip()
                raise GitError(f"Git could not diff untracked file {path!r}: {stderr}")
            patches.append(result.stdout)
        return b"".join(patches)

    def _untracked_paths(self, repo_path: Path) -> list[str]:
        output = self.run(
            repo_path,
            ["ls-files", "--others", "--exclude-standard", "-z", "--"],
        )
        return sorted(os.fsdecode(path) for path in output.split(b"\0") if path)


def validate_base_branch_name(branch: str, runner: GitRunner | None = None) -> str:
    if not branch or branch.startswith("-") or _REFNAME_PATTERN.fullmatch(branch) is None:
        raise ValueError("Invalid base branch name.")
    git = GitRunner() if runner is None else runner
    try:
        git.run(None, ["check-ref-format", "--branch", branch])
    except GitError as exc:
        raise ValueError(f"Invalid base branch name: {branch}") from exc
    return branch


def validate_write_paths(paths: Sequence[str]) -> list[str]:
    validated: list[str] = []
    for path in paths:
        if (
            not path
            or path == "."
            or path.startswith("/")
            or path.startswith(":")
            or "\x00" in path
            or "\\" in path
            or any(part in {".", ".."} for part in path.split("/"))
            or any(character in path for character in "*?[]")
        ):
            raise ValueError(f"Invalid write path: {path!r}")
        validated.append(path)
    return validated


def path_is_within_scope(path: str, write_paths: Sequence[str]) -> bool:
    return any(
        path == allowed or path.startswith(f"{allowed.rstrip('/')}/") for allowed in write_paths
    )
