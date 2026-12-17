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

from agentos.core.errors import AgentOSError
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
    IntegrationResult,
    ReconcileReport,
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


class _ApprovalVerifier(Protocol):
    async def verify(self, approval_id: uuid.UUID, project_id: uuid.UUID) -> bool: ...


class RepoManagerService:
    def __init__(
        self,
        git: GitRunner,
        store: RepoStore,
        bus: _EventBusPort,
        workspaces_root: Path,
        approvals: _ApprovalVerifier,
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
        existing = [
            workspace
            for workspace in await self.store.workspaces_for_repository(repository.id)
            if workspace.task_id == task_id
        ]
        if any(workspace.status == "active" for workspace in existing):
            raise ValueError(f"Task {task_id} already has an active Workspace.")
        attempt = len(existing) + 1
        branch = (
            f"agentos/{slug}/task-{task_id.hex[-12:]}"
            if attempt == 1
            else f"agentos/{slug}/task-{task_id.hex[-12:]}-{attempt}"
        )
        branch_ref = f"refs/heads/{branch}"
        integration_ref = f"refs/heads/{repository.integration_branch}"
        if self._ref_exists(repository.path, branch_ref):
            raise ValueError(f"Task branch {branch} already exists.")

        base_commit = os.fsdecode(
            self.git.run(
                repository.path, ["rev-parse", "--verify", "--end-of-options", integration_ref]
            )
        ).strip()
        workspace_path = _new_workspace_path(self.workspaces_root, project_id, task_id, attempt)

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
        try:
            self.git.run(
                workspace_path,
                ["symbolic-ref", "--end-of-options", "HEAD", branch_ref],
            )
        except GitError:
            self.git.run(
                repository.path, ["worktree", "remove", "--force", "--", str(workspace_path)]
            )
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

    async def integrate(self, workspace_id: uuid.UUID) -> IntegrationResult:
        workspace = await self.store.workspace(workspace_id)
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} does not exist.")
        if workspace.status != "active":
            raise ValueError(f"Workspace {workspace_id} is not active.")
        repository = await self.store.repository(workspace.repository_id)
        if repository is None or repository.integration_branch is None:
            raise ValueError(f"Repository {workspace.repository_id} has no integration branch.")

        integration_ref = f"refs/heads/{repository.integration_branch}"
        task_ref = f"refs/heads/{workspace.branch}"
        integration_commit = self._resolve_ref(repository.path, integration_ref)
        task_commit = self._resolve_ref(repository.path, task_ref)
        merge = self.git.run_process(
            repository.path,
            [
                "merge-tree",
                "--write-tree",
                "--name-only",
                "-z",
                "--end-of-options",
                integration_ref,
                task_ref,
            ],
        )
        if merge.returncode == 1:
            conflicts = self._merge_conflicts(merge.stdout)
            updated = replace(workspace, status="conflicted")
            event = Event(
                type="repo.workspace.conflicted",
                actor="repo_manager",
                project_id=repository.project_id,
                task_id=workspace.task_id,
                payload={
                    "workspace_id": str(workspace.id),
                    "branch": workspace.branch,
                    "conflicts": list(conflicts),
                },
            )
            async with self.bus.transaction() as transaction:
                await self.store.save_workspace(updated, transaction.session)
                await transaction.record(event)
            return IntegrationResult(status="conflicted", conflicts=tuple(conflicts))
        if merge.returncode != 0:
            stderr = os.fsdecode(merge.stderr).strip()
            raise GitError(f"Git merge-tree failed ({merge.returncode}): {stderr}")

        tree = self._merge_tree_id(merge.stdout)
        merge_commit = os.fsdecode(
            self.git.run(
                repository.path,
                [
                    "commit-tree",
                    tree,
                    "-p",
                    integration_commit,
                    "-p",
                    task_commit,
                    "-m",
                    f"AgentOS: integrate {workspace.branch}",
                ],
            )
        ).strip()
        self._advance_integration_ref(
            repository.path, integration_ref, merge_commit, integration_commit
        )
        updated = replace(workspace, status="integrated")
        event = Event(
            type="repo.workspace.integrated",
            actor="repo_manager",
            project_id=repository.project_id,
            task_id=workspace.task_id,
            payload={
                "workspace_id": str(workspace.id),
                "branch": workspace.branch,
                "commit": merge_commit,
            },
        )
        async with self.bus.transaction() as transaction:
            await self.store.save_workspace(updated, transaction.session)
            await transaction.record(event)
        return IntegrationResult(status="integrated", commit=merge_commit)

    async def deliver(self, project_id: uuid.UUID, approval_id: uuid.UUID) -> IntegrationResult:
        repository = await self.store.repository_by_project(project_id)
        if repository is None:
            raise ValueError(f"Project {project_id} has no managed repository.")
        if repository.status != "prepared":
            raise ValueError(f"Repository {repository.id} is not ready for Delivery.")
        if not await self.approvals.verify(approval_id, project_id):
            raise AgentOSError("Delivery requires explicit user approval.")

        inspection = await self.inspect(repository.path, repository.base_branch)
        current_branch = os.fsdecode(
            self.git.run(repository.path, ["symbolic-ref", "--quiet", "--short", "HEAD"])
        ).strip()
        if current_branch != repository.base_branch:
            raise AgentOSError(
                f"Delivery requires the recorded checkout to be on base branch "
                f"{repository.base_branch}."
            )
        if any(inspection.dirty.values()):
            raise AgentOSError("Delivery requires a clean checkout with no untracked files.")

        base_ref = f"refs/heads/{repository.base_branch}"
        integration_ref = f"refs/heads/{repository.integration_branch}"
        ancestor = self.git.run_process(
            repository.path,
            ["merge-base", "--is-ancestor", "--end-of-options", base_ref, integration_ref],
        )
        if ancestor.returncode == 1:
            return IntegrationResult(status="decision_required")
        if ancestor.returncode != 0:
            stderr = os.fsdecode(ancestor.stderr).strip()
            raise GitError(f"Could not verify Delivery ancestry: {stderr}")

        latest_inspection = await self.inspect(repository.path, repository.base_branch)
        latest_branch = os.fsdecode(
            self.git.run(repository.path, ["symbolic-ref", "--quiet", "--short", "HEAD"])
        ).strip()
        if latest_branch != repository.base_branch:
            raise AgentOSError(
                f"Delivery requires the recorded checkout to be on base branch "
                f"{repository.base_branch}."
            )
        if any(latest_inspection.dirty.values()):
            raise AgentOSError("Delivery requires a clean checkout with no untracked files.")
        self.git.run(
            repository.path,
            ["merge", "--ff-only", "--no-edit", "--end-of-options", integration_ref],
        )
        delivered_commit = self._resolve_ref(repository.path, base_ref)
        updated = replace(repository, status="delivered")
        event = Event(
            type="repo.repository.delivered",
            actor="repo_manager",
            project_id=project_id,
            payload={
                "repository_id": str(repository.id),
                "base_branch": repository.base_branch,
                "commit": delivered_commit,
            },
        )
        async with self.bus.transaction() as transaction:
            await self.store.save_repository(updated, transaction.session)
            await transaction.record(event)
        return IntegrationResult(status="delivered", commit=delivered_commit)

    async def remove_workspace(self, workspace_id: uuid.UUID) -> Workspace:
        workspace = await self.store.workspace(workspace_id)
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} does not exist.")
        repository = await self.store.repository(workspace.repository_id)
        if repository is None:
            raise ValueError(f"Repository {workspace.repository_id} does not exist.")
        self._validate_managed_workspace_path(workspace.path)
        if workspace.status == "removed":
            return workspace

        if workspace.path.exists():
            self.git.run(
                repository.path,
                ["worktree", "remove", "--", str(workspace.path)],
            )
        else:
            self.git.run(repository.path, ["worktree", "prune", "--expire=now"])

        updated = replace(workspace, status="removed")
        event = Event(
            type="repo.workspace.removed",
            actor="repo_manager",
            project_id=repository.project_id,
            task_id=workspace.task_id,
            payload={
                "workspace_id": str(workspace.id),
                "branch": workspace.branch,
                "head_commit": workspace.head_commit,
            },
        )
        async with self.bus.transaction() as transaction:
            await self.store.save_workspace(updated, transaction.session)
            await transaction.record(event)
        return updated

    async def reconcile(self, repository_id: uuid.UUID) -> ReconcileReport:
        repository = await self.store.repository(repository_id)
        if repository is None:
            raise ValueError(f"Repository {repository_id} does not exist.")
        if repository.integration_branch is None:
            raise ValueError(f"Repository {repository_id} has no integration branch.")

        workspaces = await self.store.workspaces_for_repository(repository_id)
        workspaces_by_path: dict[Path, Workspace] = {}
        for workspace in workspaces:
            path = self._validate_managed_workspace_path(workspace.path)
            workspaces_by_path[path] = workspace

        repo_path = repository.path.resolve(strict=True)
        worktree_records = self._worktree_records(repo_path)
        recreated: list[uuid.UUID] = []
        orphans: list[Path] = []
        missing_active: list[Workspace] = []
        prune_needed = False

        for worktree_path, branch_ref in worktree_records:
            if worktree_path == repo_path:
                continue
            registered_workspace = workspaces_by_path.get(worktree_path)
            if registered_workspace is None:
                orphans.append(worktree_path)
                if self._path_is_within_root(worktree_path, self.workspaces_root) and (
                    worktree_path.exists()
                ):
                    self.git.run(
                        repo_path,
                        ["worktree", "remove", "--", str(worktree_path)],
                    )
                else:
                    prune_needed = True
                continue
            if registered_workspace.status == "active":
                expected_branch = f"refs/heads/{registered_workspace.branch}"
                if branch_ref != expected_branch:
                    raise GitError(
                        f"Registered Worktree {worktree_path} is on {branch_ref!r}, "
                        f"expected {expected_branch!r}."
                    )
            elif not worktree_path.exists():
                prune_needed = True

        for workspace in workspaces:
            if workspace.status != "active":
                continue
            path = workspace.path.resolve()
            is_registered = any(record_path == path for record_path, _ in worktree_records)
            if path.exists() and not is_registered:
                raise GitError(f"Registered Worktree path {path} is not registered with Git.")
            if not path.exists():
                task_ref = f"refs/heads/{workspace.branch}"
                task_tip = self._resolve_ref(repo_path, task_ref)
                expected_tip = workspace.head_commit or workspace.base_commit
                if task_tip != expected_tip:
                    raise GitError(
                        f"Cannot recreate Worktree {workspace.id}: task branch tip "
                        f"{task_tip} differs from stored snapshot {expected_tip}."
                    )
                missing_active.append(workspace)
                prune_needed = True

        if prune_needed:
            self.git.run(repo_path, ["worktree", "prune", "--expire=now"])

        for workspace in missing_active:
            path = workspace.path.resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            task_ref = f"refs/heads/{workspace.branch}"
            self.git.run(
                repo_path,
                ["worktree", "add", "--", str(path), task_ref],
            )
            self.git.run(path, ["symbolic-ref", "--end-of-options", "HEAD", task_ref])
            recreated.append(workspace.id)

        integration_ref = f"refs/heads/{repository.integration_branch}"
        self._resolve_ref(repo_path, integration_ref)
        stored_branches = {workspace.branch for workspace in workspaces}
        checked_out_branches = {
            branch_ref
            for _, branch_ref in self._worktree_records(repo_path)
            if branch_ref is not None
        }
        deleted_branches: list[str] = []
        kept_branches: list[str] = []
        for task_ref, task_tip in self._task_branch_refs(repo_path, repository.integration_branch):
            task_branch = task_ref.removeprefix("refs/heads/")
            if task_branch in stored_branches:
                continue
            checked_out = task_ref in checked_out_branches
            ancestor = self.git.run_process(
                repo_path,
                [
                    "merge-base",
                    "--is-ancestor",
                    "--end-of-options",
                    task_ref,
                    integration_ref,
                ],
            )
            if ancestor.returncode == 0:
                if checked_out:
                    kept_branches.append(task_branch)
                else:
                    self.git.run(
                        repo_path,
                        ["update-ref", "-d", "--end-of-options", task_ref, task_tip],
                    )
                    deleted_branches.append(task_branch)
            elif ancestor.returncode == 1:
                kept_branches.append(task_branch)
            else:
                stderr = os.fsdecode(ancestor.stderr).strip()
                raise GitError(f"Could not check orphan branch ancestry: {stderr}")

        return ReconcileReport(
            recreated_workspaces=tuple(sorted(recreated)),
            orphan_worktrees=tuple(sorted(set(orphans))),
            deleted_branches=tuple(sorted(deleted_branches)),
            kept_branches=tuple(sorted(kept_branches)),
        )

    def _ref_exists(self, repo_path: Path, ref: str) -> bool:
        output = self.git.run(repo_path, ["for-each-ref", "--format=%(refname)", ref])
        return os.fsdecode(output).strip() == ref

    def _worktree_records(self, repo_path: Path) -> list[tuple[Path, str | None]]:
        output = self.git.run(repo_path, ["worktree", "list", "--porcelain", "-z"])
        records: list[tuple[Path, str | None]] = []
        worktree_path: Path | None = None
        branch_ref: str | None = None
        for field in output.split(b"\0"):
            if field.startswith(b"worktree "):
                if worktree_path is not None:
                    records.append((worktree_path.resolve(), branch_ref))
                worktree_path = Path(os.fsdecode(field.removeprefix(b"worktree ")))
                branch_ref = None
            elif field.startswith(b"branch "):
                branch_ref = os.fsdecode(field.removeprefix(b"branch "))
        if worktree_path is not None:
            records.append((worktree_path.resolve(), branch_ref))
        return records

    def _task_branch_refs(self, repo_path: Path, integration_branch: str) -> list[tuple[str, str]]:
        parts = integration_branch.split("/")
        if (
            len(parts) != 3
            or parts[0] != "agentos"
            or parts[2] != "integration"
            or _SLUG_PATTERN.fullmatch(parts[1]) is None
        ):
            raise ValueError("Stored integration branch has an invalid format.")
        prefix = f"refs/heads/agentos/{parts[1]}/task-"
        output = self.git.run(
            repo_path,
            ["for-each-ref", "--format=%(refname)%00%(objectname)", f"{prefix}*"],
        )
        branches: list[tuple[str, str]] = []
        for line in output.splitlines():
            ref, separator, commit = line.partition(b"\0")
            if not separator:
                raise GitError("Git returned malformed task branch metadata.")
            branches.append((os.fsdecode(ref), os.fsdecode(commit)))
        return branches

    def _validate_managed_workspace_path(self, path: Path) -> Path:
        resolved = path.resolve()
        if not self._path_is_within_root(resolved, self.workspaces_root):
            raise ValueError(f"Worktree path {path} is outside the managed workspaces root.")
        return resolved

    @staticmethod
    def _path_is_within_root(path: Path, root: Path) -> bool:
        canonical_path = path.resolve()
        canonical_root = root.resolve()
        return canonical_path != canonical_root and canonical_root in canonical_path.parents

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

    def _resolve_ref(self, repo_path: Path, ref: str) -> str:
        return os.fsdecode(
            self.git.run(repo_path, ["rev-parse", "--verify", "--end-of-options", ref])
        ).strip()

    @staticmethod
    def _merge_tree_id(output: bytes) -> str:
        first_field = output.split(b"\0", maxsplit=1)[0].strip()
        tree = os.fsdecode(first_field)
        if re.fullmatch(r"[0-9a-f]{40}", tree) is None:
            raise GitError("Git merge-tree did not return a valid SHA-1 tree id.")
        return tree

    @staticmethod
    def _merge_conflicts(output: bytes) -> list[str]:
        fields = output.split(b"\0")
        if fields and re.fullmatch(rb"[0-9a-f]{40}", fields[0].strip()) is not None:
            fields = fields[1:]
        if b"" in fields:
            fields = fields[: fields.index(b"")]
        return sorted(os.fsdecode(path) for path in fields if path)

    def _advance_integration_ref(
        self, repo_path: Path, ref: str, new_commit: str, old_commit: str
    ) -> None:
        args = ["update-ref", "--end-of-options", ref, new_commit, old_commit]
        for attempt in range(3):
            try:
                self.git.run(repo_path, args)
                return
            except GitError as exc:
                if "lock" not in str(exc).lower():
                    raise
                if attempt == 2:
                    raise GitError(
                        f"Integration ref lock remained after three attempts: {exc}"
                    ) from exc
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


def _new_workspace_path(
    workspaces_root: Path, project_id: uuid.UUID, task_id: uuid.UUID, attempt: int = 1
) -> Path:
    name = str(task_id) if attempt == 1 else f"{task_id}-{attempt}"
    workspace_path = workspaces_root.resolve() / str(project_id) / name
    if workspace_path.exists():
        raise ValueError(f"Worktree path {workspace_path} already exists.")
    workspace_path.parent.mkdir(parents=True, exist_ok=True)
    return workspace_path
