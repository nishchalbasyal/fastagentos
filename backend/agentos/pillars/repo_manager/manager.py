"""Deterministic Repo Manager operations."""

import os
import re
import time
import uuid
from contextlib import AbstractAsyncContextManager
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from agentos.core.ids import new_id
from agentos.infrastructure.events.model import Event
from agentos.pillars.repo_manager.git import (
    GitError,
    GitRunner,
    path_is_within_scope,
    validate_base_branch_name,
    validate_write_paths,
)
from agentos.pillars.repo_manager.interface import (
    DiffSummary,
    FileOverlap,
    RepoInspection,
    RepositoryRef,
    ScopeReport,
    Workspace,
)
from agentos.pillars.repo_manager.store import RepoStore

_SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_VERSION_PATTERN = re.compile(r"^git version (\d+)\.(\d+)(?:\.(\d+))?")
_ZERO_COMMIT = "0" * 40


class _EventTransactionPort(Protocol):
    @property
    def session(self) -> AsyncSession | None: ...

    async def record(self, event: Event) -> object: ...


class _EventBusPort(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[_EventTransactionPort]: ...


class RepoManagerService:
    def __init__(
        self,
        git: GitRunner,
        store: RepoStore,
        bus: _EventBusPort,
        workspaces_root: Path,
        approvals: object,
    ) -> None:
        self.git = git
        self.store = store
        self.bus = bus
        self.workspaces_root = workspaces_root
        self.approvals = approvals

    async def inspect(self, repo_path: Path, base_branch: str) -> RepoInspection:
        version = os.fsdecode(self.git.run(None, ["--version"])).strip()
        match = _VERSION_PATTERN.match(version)
        if match is None:
            raise ValueError(f"Could not determine Git version from {version!r}.")
        major, minor = int(match.group(1)), int(match.group(2))
        if (major, minor) < (2, 38):
            raise ValueError(f"Git 2.38 or newer is required; detected {version}.")

        canonical_path = _canonical_repo_path(repo_path, self.workspaces_root)
        validate_base_branch_name(base_branch, self.git)

        top_level = Path(
            os.fsdecode(self.git.run(canonical_path, ["rev-parse", "--show-toplevel"])).strip()
        )
        top_level = _canonical_path(top_level)
        if canonical_path != top_level:
            raise ValueError("Repository path must be the repository's top-level directory.")
        object_format = os.fsdecode(
            self.git.run(canonical_path, ["rev-parse", "--show-object-format=storage"])
        ).strip()
        if object_format != "sha1":
            raise ValueError("Only SHA-1 repositories are supported; SHA-256 is not supported.")

        base_ref = f"refs/heads/{base_branch}"
        base_commit = os.fsdecode(
            self.git.run(canonical_path, ["rev-parse", "--verify", "--end-of-options", base_ref])
        ).strip()
        dirty = self._dirty_files(canonical_path)
        return RepoInspection(
            path=canonical_path,
            base_branch=base_branch,
            base_commit=base_commit,
            dirty=dirty,
            object_format=object_format,
            git_version=version.removeprefix("git version "),
        )

    async def prepare(
        self, project_id: uuid.UUID, repo_path: Path, base_branch: str, slug: str
    ) -> RepositoryRef:
        if _SLUG_PATTERN.fullmatch(slug) is None:
            raise ValueError("Project slug must match ^[a-z0-9][a-z0-9-]{0,62}$.")
        existing = await self.store.repository_by_project(project_id)
        if existing is not None:
            raise ValueError(f"Project {project_id} already has a managed repository.")

        inspection = await self.inspect(repo_path, base_branch)
        if any(inspection.dirty.values()):
            raise ValueError(
                "Cannot prepare a repository with staged, unstaged, or untracked files."
            )

        integration_branch = f"agentos/{slug}/integration"
        integration_ref = f"refs/heads/{integration_branch}"
        if self._ref_exists(inspection.path, integration_ref):
            raise ValueError(f"Integration branch {integration_branch} already exists.")
        try:
            self.git.run(
                inspection.path,
                [
                    "update-ref",
                    "--create-reflog",
                    "--end-of-options",
                    integration_ref,
                    inspection.base_commit,
                    _ZERO_COMMIT,
                ],
            )
        except GitError as exc:
            raise GitError(
                f"Could not create integration branch {integration_branch}: {exc}"
            ) from exc

        repository = RepositoryRef(
            id=new_id(),
            project_id=project_id,
            path=inspection.path,
            base_branch=base_branch,
            base_commit=inspection.base_commit,
            integration_branch=integration_branch,
            status="prepared",
        )
        await self.store.save_repository(repository)
        return repository

    async def create_workspace(
        self, project_id: uuid.UUID, task_id: uuid.UUID, write_paths: list[str]
    ) -> Workspace:
        validated_paths = validate_write_paths(write_paths)
        repository = await self.store.repository_by_project(project_id)
        if repository is None or repository.integration_branch is None:
            raise ValueError(f"Project {project_id} has no prepared repository.")

        branch_prefix, slug, branch_suffix = repository.integration_branch.split("/", 2)
        if (
            branch_prefix != "agentos"
            or branch_suffix != "integration"
            or _SLUG_PATTERN.fullmatch(slug) is None
        ):
            raise ValueError("Stored integration branch has an invalid format.")
        branch = f"agentos/{slug}/task-{task_id.hex[-12:]}"
        branch_ref = f"refs/heads/{branch}"
        integration_ref = f"refs/heads/{repository.integration_branch}"
        if self._ref_exists(repository.path, branch_ref):
            raise ValueError(f"Task branch {branch} already exists.")

        base_commit = os.fsdecode(
            self.git.run(
                repository.path, ["rev-parse", "--verify", "--end-of-options", integration_ref]
            )
        ).strip()
        workspace_path = _new_workspace_path(self.workspaces_root, project_id, task_id)

        try:
            self.git.run(
                repository.path,
                [
                    "update-ref",
                    "--create-reflog",
                    "--end-of-options",
                    branch_ref,
                    base_commit,
                    _ZERO_COMMIT,
                ],
            )
        except GitError as exc:
            raise ValueError(
                f"Task branch {branch} already exists or could not be created."
            ) from exc
        try:
            self.git.run(
                repository.path,
                ["worktree", "add", "--", str(workspace_path), branch_ref],
            )
        except GitError:
            self.git.run(
                repository.path,
                ["update-ref", "-d", "--end-of-options", branch_ref, base_commit],
            )
            raise

        workspace = Workspace(
            id=new_id(),
            task_id=task_id,
            repository_id=repository.id,
            path=workspace_path,
            branch=branch,
            base_commit=base_commit,
            head_commit=None,
            write_paths=tuple(validated_paths),
            status="active",
        )
        await self.store.save_workspace(workspace)
        return workspace

    async def snapshot(self, workspace_id: uuid.UUID, message: str) -> str | None:
        workspace = await self.store.workspace(workspace_id)
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} does not exist.")
        if not any(self._dirty_files(workspace.path).values()):
            return None

        self._run_with_index_lock_retry(workspace.path, ["add", "-A", "--"])
        self._run_with_index_lock_retry(workspace.path, ["commit", "-m", message])
        commit = os.fsdecode(
            self.git.run(
                workspace.path,
                ["rev-parse", "--verify", "--end-of-options", "HEAD"],
            )
        ).strip()
        updated = replace(workspace, head_commit=commit)
        repository = await self.store.repository(workspace.repository_id)
        if repository is None:
            raise ValueError(f"Repository {workspace.repository_id} does not exist.")
        event = Event(
            type="repo.workspace.snapshotted",
            actor="repo_manager",
            project_id=repository.project_id,
            task_id=workspace.task_id,
            payload={
                "workspace_id": str(workspace.id),
                "branch": workspace.branch,
                "commit": commit,
            },
        )
        async with self.bus.transaction() as transaction:
            await self.store.save_workspace(updated, transaction.session)
            await transaction.record(event)
        return commit

    async def verify_scope(self, workspace_id: uuid.UUID) -> ScopeReport:
        workspace = await self.store.workspace(workspace_id)
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} does not exist.")
        paths = self.git.changed_paths(workspace.path, workspace.base_commit)
        violations = tuple(
            sorted(
                {path for path in paths if not path_is_within_scope(path, workspace.write_paths)}
            )
        )
        if violations:
            repository = await self.store.repository(workspace.repository_id)
            if repository is None:
                raise ValueError(f"Repository {workspace.repository_id} does not exist.")
            event = Event(
                type="repo.scope.violated",
                actor="repo_manager",
                project_id=repository.project_id,
                task_id=workspace.task_id,
                payload={"workspace_id": str(workspace.id), "paths": list(violations)},
            )
            async with self.bus.transaction() as transaction:
                await transaction.record(event)
        return ScopeReport(workspace_id=workspace_id, violations=violations)

    async def diff(self, workspace_id: uuid.UUID) -> DiffSummary:
        workspace = await self.store.workspace(workspace_id)
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} does not exist.")
        paths = self.git.changed_paths(workspace.path, workspace.base_commit)
        contents = self.git.diff_bytes(workspace.path, workspace.base_commit)
        return DiffSummary(workspace_id=workspace_id, paths=tuple(paths), diff=contents)

    async def overlapping_changes(self, workspace_ids: list[uuid.UUID]) -> list[FileOverlap]:
        changed: dict[str, set[uuid.UUID]] = {}
        for workspace_id in workspace_ids:
            workspace = await self.store.workspace(workspace_id)
            if workspace is None:
                raise ValueError(f"Workspace {workspace_id} does not exist.")
            for path in self.git.changed_paths(workspace.path, workspace.base_commit):
                changed.setdefault(path, set()).add(workspace_id)
        return [
            FileOverlap(path=path, workspace_ids=tuple(sorted(workspace_ids)))
            for path, workspace_ids in sorted(changed.items())
            if len(workspace_ids) > 1
        ]

    def _ref_exists(self, repo_path: Path, ref: str) -> bool:
        output = self.git.run(repo_path, ["for-each-ref", "--format=%(refname)", ref])
        return os.fsdecode(output).strip() == ref

    def _dirty_files(self, repo_path: Path) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {"staged": [], "unstaged": [], "untracked": []}
        records = self.git.run(
            repo_path, ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--"]
        ).split(b"\0")
        index = 0
        while index < len(records):
            record = records[index]
            index += 1
            if not record:
                continue
            status = record[:2].decode("ascii")
            path = os.fsdecode(record[3:])
            if status == "??":
                result["untracked"].append(path)
            else:
                if status[0] != " ":
                    result["staged"].append(path)
                if status[1] != " ":
                    result["unstaged"].append(path)
                if ("R" in status or "C" in status) and index < len(records) and records[index]:
                    result["staged" if status[0] != " " else "unstaged"].append(
                        os.fsdecode(records[index])
                    )
                    index += 1
        return {key: sorted(paths) for key, paths in result.items()}

    def _run_with_index_lock_retry(self, repo_path: Path, args: list[str]) -> None:
        for attempt in range(3):
            try:
                self.git.run(repo_path, args)
                return
            except GitError as exc:
                if "index.lock" not in str(exc):
                    raise
                if attempt == 2:
                    raise GitError(f"Git index lock remained after three attempts: {exc}") from exc
                time.sleep(0.05 * (2**attempt))


def _canonical_repo_path(repo_path: Path, workspaces_root: Path) -> Path:
    canonical_path = repo_path.resolve(strict=True)
    if not canonical_path.is_dir():
        raise ValueError("Repository path must be a directory.")
    root = workspaces_root.resolve()
    if canonical_path == root or root in canonical_path.parents:
        raise ValueError("Repository must be outside the workspaces root.")
    return canonical_path


def _canonical_path(path: Path) -> Path:
    return path.resolve()


def _new_workspace_path(workspaces_root: Path, project_id: uuid.UUID, task_id: uuid.UUID) -> Path:
    workspace_path = workspaces_root.resolve() / str(project_id) / str(task_id)
    if workspace_path.exists():
        raise ValueError(f"Worktree path {workspace_path} already exists.")
    workspace_path.parent.mkdir(parents=True, exist_ok=True)
    return workspace_path
