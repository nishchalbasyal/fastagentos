"""In-memory collaborators for Repo Manager unit tests."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from agentos.infrastructure.events.model import Event
from agentos.pillars.repo_manager.interface import RepositoryRef, Workspace


class InMemoryRepoStore:
    def __init__(self) -> None:
        self.repositories: dict[UUID, RepositoryRef] = {}
        self.workspaces: dict[UUID, Workspace] = {}

    async def save_repository(
        self, repository: RepositoryRef, session: AsyncSession | None = None
    ) -> None:
        self.repositories[repository.id] = repository

    async def repository_by_project(
        self, project_id: UUID, session: AsyncSession | None = None
    ) -> RepositoryRef | None:
        return next(
            (
                repository
                for repository in self.repositories.values()
                if repository.project_id == project_id
            ),
            None,
        )

    async def repository(
        self, repository_id: UUID, session: AsyncSession | None = None
    ) -> RepositoryRef | None:
        return self.repositories.get(repository_id)

    async def save_workspace(
        self, workspace: Workspace, session: AsyncSession | None = None
    ) -> None:
        self.workspaces[workspace.id] = workspace

    async def workspace(
        self, workspace_id: UUID, session: AsyncSession | None = None
    ) -> Workspace | None:
        return self.workspaces.get(workspace_id)

    async def workspaces_for_repository(
        self,
        repository_id: UUID,
        active_only: bool = False,
        session: AsyncSession | None = None,
    ) -> list[Workspace]:
        return [
            workspace
            for workspace in self.workspaces.values()
            if workspace.repository_id == repository_id
            and (not active_only or workspace.status == "active")
        ]


class FakeEventTransaction:
    def __init__(self, events: list[Event]) -> None:
        self._events = events
        self.session: AsyncSession | None = None

    async def record(self, event: Event) -> Event:
        self._events.append(event)
        return event


class FakeEventBus:
    def __init__(self) -> None:
        self.events: list[Event] = []

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[FakeEventTransaction]:
        pending: list[Event] = []
        yield FakeEventTransaction(pending)
        self.events.extend(pending)


class FakeApprovals:
    def __init__(self, approved: bool = False) -> None:
        self.approved = approved

    async def verify(self, approval_id: UUID, project_id: UUID) -> bool:
        return self.approved
