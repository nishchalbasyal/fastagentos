"""Public Repo Manager value objects and cross-Pillar protocol."""

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class RepoInspection:
    path: Path
    base_branch: str
    base_commit: str
    dirty: dict[str, list[str]]
    object_format: str
    git_version: str


@dataclass(frozen=True)
class RepositoryRef:
    id: uuid.UUID
    project_id: uuid.UUID
    path: Path
    base_branch: str
    base_commit: str
    integration_branch: str | None
    status: str


@dataclass(frozen=True)
class Workspace:
    id: uuid.UUID
    task_id: uuid.UUID
    repository_id: uuid.UUID
    path: Path
    branch: str
    base_commit: str
    head_commit: str | None
    write_paths: tuple[str, ...]
    status: str


@dataclass(frozen=True)
class ScopeReport:
    workspace_id: uuid.UUID
    violations: tuple[str, ...]


@dataclass(frozen=True)
class DiffSummary:
    workspace_id: uuid.UUID
    paths: tuple[str, ...]
    diff: bytes


@dataclass(frozen=True)
class FileOverlap:
    path: str
    workspace_ids: tuple[uuid.UUID, ...]


@dataclass(frozen=True)
class IntegrationResult:
    status: str
    commit: str | None = None
    conflicts: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReconcileReport:
    recreated_workspaces: tuple[uuid.UUID, ...] = ()
    orphan_worktrees: tuple[Path, ...] = ()
    deleted_branches: tuple[str, ...] = ()
    kept_branches: tuple[str, ...] = ()


class RepoManager(Protocol):
    async def inspect(self, repo_path: Path, base_branch: str) -> RepoInspection: ...

    async def prepare(
        self, project_id: uuid.UUID, repo_path: Path, base_branch: str, slug: str
    ) -> RepositoryRef: ...

    async def create_workspace(
        self, project_id: uuid.UUID, task_id: uuid.UUID, write_paths: list[str]
    ) -> Workspace: ...

    async def snapshot(self, workspace_id: uuid.UUID, message: str) -> str | None: ...

    async def verify_scope(self, workspace_id: uuid.UUID) -> ScopeReport: ...

    async def diff(self, workspace_id: uuid.UUID) -> DiffSummary: ...

    async def overlapping_changes(self, workspace_ids: list[uuid.UUID]) -> list[FileOverlap]: ...

    async def integrate(self, workspace_id: uuid.UUID) -> IntegrationResult: ...

    async def deliver(self, project_id: uuid.UUID, approval_id: uuid.UUID) -> IntegrationResult: ...

    async def remove_workspace(self, workspace_id: uuid.UUID) -> Workspace: ...

    async def reconcile(self, repository_id: uuid.UUID) -> ReconcileReport: ...
