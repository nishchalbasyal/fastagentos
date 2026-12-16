"""Persistence contract for Repo Manager state."""

import uuid
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from agentos.pillars.repo_manager.interface import RepositoryRef, Workspace


class RepoStore(Protocol):
    async def save_repository(
        self, repository: RepositoryRef, session: AsyncSession | None = None
    ) -> None: ...

    async def repository_by_project(
        self, project_id: uuid.UUID, session: AsyncSession | None = None
    ) -> RepositoryRef | None: ...

    async def repository(
        self, repository_id: uuid.UUID, session: AsyncSession | None = None
    ) -> RepositoryRef | None: ...

    async def save_workspace(
        self, workspace: Workspace, session: AsyncSession | None = None
    ) -> None: ...

    async def workspace(
        self, workspace_id: uuid.UUID, session: AsyncSession | None = None
    ) -> Workspace | None: ...

    async def workspaces_for_repository(
        self,
        repository_id: uuid.UUID,
        active_only: bool = False,
        session: AsyncSession | None = None,
    ) -> list[Workspace]: ...
