"""PostgreSQL implementation of the Repo Manager persistence contract."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.infrastructure.storage.postgres.models import RepositoryRow, WorkspaceRow
from agentos.pillars.repo_manager.interface import RepositoryRef, Workspace


class PostgresRepoStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def save_repository(
        self, repository: RepositoryRef, session: AsyncSession | None = None
    ) -> None:
        if session is None:
            async with self._session_factory() as owned_session, owned_session.begin():
                await self.save_repository(repository, owned_session)
            return
        row = await session.get(RepositoryRow, repository.id)
        if row is None:
            row = RepositoryRow(
                id=repository.id,
                project_id=repository.project_id,
                path=str(repository.path),
                base_branch=repository.base_branch,
                base_commit=repository.base_commit,
                integration_branch=repository.integration_branch,
                status=repository.status,
            )
            session.add(row)
        else:
            row.path = str(repository.path)
            row.base_branch = repository.base_branch
            row.base_commit = repository.base_commit
            row.integration_branch = repository.integration_branch
            row.status = repository.status

    async def repository_by_project(
        self, project_id: uuid.UUID, session: AsyncSession | None = None
    ) -> RepositoryRef | None:
        if session is not None:
            result = await session.execute(
                select(RepositoryRow).where(RepositoryRow.project_id == project_id)
            )
            row = result.scalar_one_or_none()
        else:
            async with self._session_factory() as owned_session:
                result = await owned_session.execute(
                    select(RepositoryRow).where(RepositoryRow.project_id == project_id)
                )
                row = result.scalar_one_or_none()
        return None if row is None else self._repository_ref(row)

    async def repository(
        self, repository_id: uuid.UUID, session: AsyncSession | None = None
    ) -> RepositoryRef | None:
        if session is not None:
            row = await session.get(RepositoryRow, repository_id)
        else:
            async with self._session_factory() as owned_session:
                row = await owned_session.get(RepositoryRow, repository_id)
        return None if row is None else self._repository_ref(row)

    async def save_workspace(
        self, workspace: Workspace, session: AsyncSession | None = None
    ) -> None:
        if session is None:
            async with self._session_factory() as owned_session, owned_session.begin():
                await self.save_workspace(workspace, owned_session)
            return
        row = await session.get(WorkspaceRow, workspace.id)
        if row is None:
            row = WorkspaceRow(
                id=workspace.id,
                task_id=workspace.task_id,
                repository_id=workspace.repository_id,
                path=str(workspace.path),
                branch=workspace.branch,
                base_commit=workspace.base_commit,
                head_commit=workspace.head_commit,
                write_paths=list(workspace.write_paths),
                status=workspace.status,
            )
            session.add(row)
        else:
            row.head_commit = workspace.head_commit
            row.status = workspace.status
            if workspace.status == "integrated" and row.integrated_at is None:
                row.integrated_at = datetime.now(UTC)
            if workspace.status == "removed" and row.removed_at is None:
                row.removed_at = datetime.now(UTC)

    async def workspace(
        self, workspace_id: uuid.UUID, session: AsyncSession | None = None
    ) -> Workspace | None:
        if session is not None:
            row = await session.get(WorkspaceRow, workspace_id)
        else:
            async with self._session_factory() as owned_session:
                row = await owned_session.get(WorkspaceRow, workspace_id)
        return None if row is None else self._workspace(row)

    async def workspaces_for_repository(
        self,
        repository_id: uuid.UUID,
        active_only: bool = False,
        session: AsyncSession | None = None,
    ) -> list[Workspace]:
        statement = select(WorkspaceRow).where(WorkspaceRow.repository_id == repository_id)
        if active_only:
            statement = statement.where(WorkspaceRow.status == "active")
        if session is not None:
            rows = (await session.execute(statement)).scalars().all()
        else:
            async with self._session_factory() as owned_session:
                rows = (await owned_session.execute(statement)).scalars().all()
        return [self._workspace(row) for row in rows]

    @staticmethod
    def _repository_ref(row: RepositoryRow) -> RepositoryRef:
        return RepositoryRef(
            id=row.id,
            project_id=row.project_id,
            path=Path(row.path),
            base_branch=row.base_branch,
            base_commit=row.base_commit,
            integration_branch=row.integration_branch,
            status=row.status,
        )

    @staticmethod
    def _workspace(row: WorkspaceRow) -> Workspace:
        if row.task_id is None:
            raise ValueError(f"Workspace {row.id} does not have a Task id.")
        return Workspace(
            id=row.id,
            task_id=row.task_id,
            repository_id=row.repository_id,
            path=Path(row.path),
            branch=row.branch,
            base_commit=row.base_commit,
            head_commit=row.head_commit,
            write_paths=tuple(row.write_paths),
            status=row.status,
        )
