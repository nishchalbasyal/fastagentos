"""PostgreSQL storage for Projects and their discovery questions."""

import uuid
from collections.abc import Sequence
from typing import cast

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.infrastructure.storage.postgres.models import DiscoveryQuestionRow, ProjectRow
from agentos.pillars.master_agent.interface import (
    DiscoveryAnswer,
    DiscoveryQuestionView,
    ProjectStatus,
    ProjectView,
    QuestionState,
)
from agentos.pillars.master_agent.store import NewQuestion, ProjectRecord


def _question_view(row: DiscoveryQuestionRow) -> DiscoveryQuestionView:
    state: QuestionState = (
        "answered" if row.answer is not None else "skipped" if row.skipped_at else "open"
    )
    return DiscoveryQuestionView(
        question_id=row.id,
        ordinal=row.ordinal,
        question=row.question,
        rationale=row.rationale,
        state=state,
        answer=row.answer,
        answered_at=row.answered_at,
        skipped_at=row.skipped_at,
    )


class PostgresProjectStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create(self, record: ProjectRecord, session: AsyncSession | None = None) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.create(record, owned)
            return
        session.add(
            ProjectRow(
                id=record.project_id,
                name=record.name,
                slug=record.slug,
                goal=record.goal,
                repo_path=record.repo_path,
                base_branch=record.base_branch,
                status="draft",
                budget_usd=record.budget_usd,
            )
        )
        await session.flush()

    async def status(
        self,
        project_id: uuid.UUID,
        session: AsyncSession | None = None,
        *,
        for_update: bool = False,
    ) -> ProjectStatus | None:
        if session is None:
            async with self._session_factory() as owned:
                return await self.status(project_id, owned, for_update=for_update)
        query = select(ProjectRow.status).where(ProjectRow.id == project_id)
        if for_update:
            query = query.with_for_update()
        return cast(ProjectStatus | None, await session.scalar(query))

    async def set_status(
        self, project_id: uuid.UUID, status: ProjectStatus, session: AsyncSession | None = None
    ) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.set_status(project_id, status, owned)
            return
        await session.execute(
            update(ProjectRow)
            .where(ProjectRow.id == project_id)
            .values(status=status, updated_at=func.now())
        )

    async def add_questions(
        self,
        project_id: uuid.UUID,
        questions: Sequence[NewQuestion],
        session: AsyncSession | None = None,
    ) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.add_questions(project_id, questions, owned)
            return
        session.add_all(
            DiscoveryQuestionRow(
                id=question.question_id,
                project_id=project_id,
                ordinal=question.ordinal,
                question=question.question,
                rationale=question.rationale,
            )
            for question in questions
        )
        await session.flush()

    async def record_answer(
        self, project_id: uuid.UUID, answer: DiscoveryAnswer, session: AsyncSession | None = None
    ) -> bool:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                return await self.record_answer(project_id, answer, owned)
        values = (
            {"answer": None, "answered_at": None, "skipped_at": func.now()}
            if answer.skip
            else {"answer": answer.answer, "answered_at": func.now(), "skipped_at": None}
        )
        updated = await session.scalar(
            update(DiscoveryQuestionRow)
            .where(
                DiscoveryQuestionRow.id == answer.question_id,
                DiscoveryQuestionRow.project_id == project_id,
            )
            .values(**values)
            .returning(DiscoveryQuestionRow.id)
        )
        return updated is not None

    async def view(
        self, project_id: uuid.UUID, session: AsyncSession | None = None
    ) -> ProjectView | None:
        if session is None:
            async with self._session_factory() as owned:
                return await self.view(project_id, owned)
        project = await session.get(ProjectRow, project_id, populate_existing=True)
        if project is None:
            return None
        rows = await session.scalars(
            select(DiscoveryQuestionRow)
            .where(DiscoveryQuestionRow.project_id == project_id)
            .order_by(DiscoveryQuestionRow.ordinal)
            .execution_options(populate_existing=True)
        )
        return ProjectView(
            project_id=project.id,
            name=project.name,
            slug=project.slug,
            goal=project.goal,
            repo_path=project.repo_path,
            base_branch=project.base_branch,
            status=cast(ProjectStatus, project.status),
            budget_usd=project.budget_usd,
            questions=tuple(_question_view(row) for row in rows),
        )
