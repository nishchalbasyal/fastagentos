"""PostgreSQL storage for Projects and their discovery questions."""

import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from typing import cast

from pydantic import JsonValue, TypeAdapter
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.infrastructure.storage.postgres.models import (
    DiscoveryQuestionRow,
    MilestoneRow,
    ProjectPlanRow,
    ProjectRow,
    TaskDependencyRow,
    TaskRow,
)
from agentos.pillars.master_agent.interface import (
    DiscoveryAnswer,
    DiscoveryQuestionView,
    MilestoneView,
    PlanDraft,
    PlanRosterView,
    PlanStatus,
    PlanView,
    ProjectStatus,
    ProjectView,
    QuestionState,
    TaskChangedError,
    TaskStatus,
    TaskView,
)
from agentos.pillars.master_agent.store import (
    NewPlan,
    NewQuestion,
    ProjectRecord,
    ProvisioningStep,
)
from agentos.pillars.multi_agent_manager.interface import TaskAssignmentContext

_JSON_OBJECT = TypeAdapter(dict[str, JsonValue])
_ROSTER = TypeAdapter(PlanRosterView)
# Advisory lock namespace for tick(); the MultiAgent Manager's assignment lock uses 0x4D324D33.
_TICK_LOCK_KEY = 0x4D324D36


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
            spent_usd=project.spent_usd,
            max_concurrency=project.max_concurrency,
            questions=tuple(_question_view(row) for row in rows),
        )

    async def save_plan(self, plan: NewPlan, session: AsyncSession | None = None) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.save_plan(plan, owned)
            return
        session.add(
            ProjectPlanRow(
                id=plan.plan_id,
                project_id=plan.project_id,
                version=plan.version,
                status="proposed",
                summary=plan.summary,
                plan=plan.plan.model_dump(mode="json"),
                budget_estimate_usd=plan.budget_estimate_usd,
                flagged_capabilities=list(plan.flagged_capabilities),
                created_by_session_id=plan.created_by_session_id,
            )
        )
        await session.flush()
        for milestone in plan.milestones:
            session.add(
                MilestoneRow(
                    id=milestone.milestone_id,
                    plan_id=plan.plan_id,
                    ordinal=milestone.ordinal,
                    title=milestone.title,
                    description=milestone.description,
                )
            )
        task_ids = {task.key: task.task_id for task in plan.tasks}
        for task in plan.tasks:
            session.add(
                TaskRow(
                    id=task.task_id,
                    project_id=plan.project_id,
                    plan_id=plan.plan_id,
                    key=task.key,
                    title=task.title,
                    description=task.description,
                    role=task.role,
                    required_capabilities=list(task.required_capabilities),
                    suggested_workflow=task.suggested_workflow,
                    reviewer_capability=task.reviewer_capability,
                    status="pending",
                    priority=task.priority,
                    acceptance_criteria=list(task.acceptance_criteria),
                    write_paths=list(task.write_paths),
                    resource_request=dict(task.resources),
                    estimated_cost_usd=task.estimated_cost_usd,
                    max_review_cycles=task.max_review_cycles,
                )
            )
        await session.flush()
        for task in plan.tasks:
            for dependency_key in task.depends_on:
                session.add(
                    TaskDependencyRow(
                        task_id=task.task_id,
                        depends_on_task_id=task_ids[dependency_key],
                    )
                )
        await session.flush()

    async def plan(
        self,
        project_id: uuid.UUID,
        session: AsyncSession | None = None,
        *,
        for_update: bool = False,
    ) -> PlanView | None:
        if session is None:
            async with self._session_factory() as owned:
                return await self.plan(project_id, owned, for_update=for_update)
        query = (
            select(ProjectPlanRow)
            .where(ProjectPlanRow.project_id == project_id)
            .order_by(ProjectPlanRow.version.desc())
            .limit(1)
        )
        if for_update:
            query = query.with_for_update()
        row = await session.scalar(query)
        return None if row is None else await self._plan_view(row, session)

    async def plan_by_id(
        self, plan_id: uuid.UUID, session: AsyncSession | None = None
    ) -> PlanView | None:
        if session is None:
            async with self._session_factory() as owned:
                return await self.plan_by_id(plan_id, owned)
        row = await session.get(ProjectPlanRow, plan_id, populate_existing=True)
        return None if row is None else await self._plan_view(row, session)

    async def _plan_view(self, row: ProjectPlanRow, session: AsyncSession) -> PlanView:
        draft = PlanDraft.model_validate(row.plan)
        milestone_rows = (
            await session.scalars(
                select(MilestoneRow)
                .where(MilestoneRow.plan_id == row.id)
                .order_by(MilestoneRow.ordinal)
                .execution_options(populate_existing=True)
            )
        ).all()
        task_rows = (
            await session.scalars(
                select(TaskRow)
                .where(TaskRow.plan_id == row.id)
                .execution_options(populate_existing=True)
            )
        ).all()
        dependencies = await self._dependency_keys(session, [task.id for task in task_rows])
        order = {task.key: index for index, task in enumerate(draft.tasks)}
        tasks = [
            _task_view(task, dependencies.get(task.id, ()))
            for task in sorted(task_rows, key=lambda task: (order.get(task.key, 10**6), task.key))
        ]
        roster = None if row.roster is None else _ROSTER.validate_python(row.roster)
        return PlanView(
            plan_id=row.id,
            project_id=row.project_id,
            version=row.version,
            status=cast(PlanStatus, row.status),
            summary=row.summary,
            milestones=tuple(
                MilestoneView(
                    milestone_id=milestone.id,
                    ordinal=milestone.ordinal,
                    title=milestone.title,
                    description=milestone.description,
                )
                for milestone in milestone_rows
            ),
            tasks=tuple(tasks),
            budget_estimate_usd=row.budget_estimate_usd,
            flagged_capabilities=tuple(row.flagged_capabilities),
            roster=roster,
            created_by_session_id=row.created_by_session_id,
            decided_at=row.decided_at,
            decision_note=row.decision_note,
            workforce_recruited_at=row.workforce_recruited_at,
            repository_prepared_at=row.repository_prepared_at,
        )

    async def _dependency_keys(
        self, session: AsyncSession, task_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[str, ...]]:
        if not task_ids:
            return {}
        rows = (
            await session.execute(
                select(TaskDependencyRow.task_id, TaskRow.key)
                .join(TaskRow, TaskRow.id == TaskDependencyRow.depends_on_task_id)
                .where(TaskDependencyRow.task_id.in_(task_ids))
                .order_by(TaskRow.key)
            )
        ).all()
        result: dict[uuid.UUID, list[str]] = {}
        for task_id, key in rows:
            result.setdefault(task_id, []).append(key)
        return {task_id: tuple(keys) for task_id, keys in result.items()}

    async def save_plan_snapshot(
        self,
        plan_id: uuid.UUID,
        summary: str,
        plan: PlanDraft,
        budget_estimate_usd: Decimal,
        flagged_capabilities: tuple[str, ...],
        session: AsyncSession | None = None,
    ) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.save_plan_snapshot(
                    plan_id, summary, plan, budget_estimate_usd, flagged_capabilities, owned
                )
            return
        await session.execute(
            update(ProjectPlanRow)
            .where(ProjectPlanRow.id == plan_id)
            .values(
                summary=summary,
                plan=plan.model_dump(mode="json"),
                budget_estimate_usd=budget_estimate_usd,
                flagged_capabilities=list(flagged_capabilities),
            )
        )

    async def save_plan_roster(
        self,
        plan_id: uuid.UUID,
        roster: dict[str, JsonValue] | None,
        session: AsyncSession | None = None,
    ) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.save_plan_roster(plan_id, roster, owned)
            return
        await session.execute(
            update(ProjectPlanRow).where(ProjectPlanRow.id == plan_id).values(roster=roster)
        )

    async def decide_plan(
        self,
        plan_id: uuid.UUID,
        status: PlanStatus,
        decision_note: str | None,
        decided_at: datetime | None,
        session: AsyncSession | None = None,
    ) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.decide_plan(plan_id, status, decision_note, decided_at, owned)
            return
        await session.execute(
            update(ProjectPlanRow)
            .where(ProjectPlanRow.id == plan_id)
            .values(status=status, decision_note=decision_note, decided_at=decided_at)
        )

    async def mark_provisioned(
        self,
        plan_id: uuid.UUID,
        step: ProvisioningStep,
        at: datetime,
        session: AsyncSession | None = None,
    ) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.mark_provisioned(plan_id, step, at, owned)
            return
        values = (
            {"workforce_recruited_at": at}
            if step == "workforce"
            else {"repository_prepared_at": at}
        )
        await session.execute(
            update(ProjectPlanRow).where(ProjectPlanRow.id == plan_id).values(**values)
        )

    @asynccontextmanager
    async def tick_lock(self, project_id: uuid.UUID) -> AsyncIterator[bool]:
        """A session-level advisory lock on one connection kept for the whole tick.

        AUTOCOMMIT keeps no transaction open while the tick waits on Sessions; the lock ends
        with `pg_advisory_unlock`, or with the connection if the process dies.
        """
        async with self._session_factory() as session:
            connection = await session.connection(
                execution_options={"isolation_level": "AUTOCOMMIT"}
            )
            params = {"lock_key": _TICK_LOCK_KEY, "project_id": str(project_id)}
            acquired = bool(
                await connection.scalar(
                    text("SELECT pg_try_advisory_lock(:lock_key, hashtext(:project_id))"), params
                )
            )
            try:
                yield acquired
            finally:
                if acquired:
                    await connection.execute(
                        text("SELECT pg_advisory_unlock(:lock_key, hashtext(:project_id))"),
                        params,
                    )

    async def task(
        self, task_id: uuid.UUID, session: AsyncSession | None = None
    ) -> TaskView | None:
        if session is None:
            async with self._session_factory() as owned:
                return await self.task(task_id, owned)
        row = await session.get(TaskRow, task_id, populate_existing=True)
        if row is None:
            return None
        dependencies = await self._dependency_keys(session, [row.id])
        return _task_view(row, dependencies.get(row.id, ()))

    async def save_task(
        self,
        task: TaskView,
        session: AsyncSession | None = None,
        *,
        expected_status: TaskStatus | None = None,
    ) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.save_task(task, owned, expected_status=expected_status)
            return
        row = await session.get(
            TaskRow,
            task.task_id,
            with_for_update=expected_status is not None,
            populate_existing=True,
        )
        if row is None:
            raise LookupError(f"No Task {task.task_id}.")
        if expected_status is not None and row.status != expected_status:
            raise TaskChangedError(task.task_id, expected_status, row.status)
        row.title = task.title
        row.description = task.description
        row.role = task.role
        row.required_capabilities = list(task.required_capabilities)
        row.suggested_workflow = task.suggested_workflow
        row.reviewer_capability = task.reviewer_capability
        row.status = task.status
        row.blocked_reason = task.blocked_reason
        row.priority = task.priority
        row.acceptance_criteria = list(task.acceptance_criteria)
        row.write_paths = list(task.write_paths)
        row.resource_request = dict(task.resources)
        row.estimated_cost_usd = task.estimated_cost_usd
        row.review_cycles = task.review_cycles
        row.max_review_cycles = task.max_review_cycles
        row.conflict_count = task.conflict_count
        row.attempt = task.attempt
        row.agent_instance_id = task.agent_instance_id
        row.workspace_id = task.workspace_id
        row.session_id = task.session_id
        row.ready_at = task.ready_at
        row.started_at = task.started_at
        row.completed_at = task.completed_at
        row.review_findings = list(task.review_findings)
        row.updated_at = func.now()
        await session.execute(
            delete(TaskDependencyRow).where(TaskDependencyRow.task_id == task.task_id)
        )
        await session.flush()
        if task.depends_on:
            dependency_ids = {
                key: dependency_id
                for key, dependency_id in (
                    await session.execute(
                        select(TaskRow.key, TaskRow.id).where(
                            TaskRow.project_id == row.project_id,
                            TaskRow.key.in_(task.depends_on),
                        )
                    )
                ).all()
            }
            missing = [key for key in task.depends_on if key not in dependency_ids]
            if missing:
                raise ValueError(f"Unknown dependency key(s) for Task {task.key}: {missing}")
            for key in task.depends_on:
                session.add(
                    TaskDependencyRow(task_id=task.task_id, depends_on_task_id=dependency_ids[key])
                )
        await session.flush()

    async def delete_task(self, task_id: uuid.UUID, session: AsyncSession | None = None) -> None:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                await self.delete_task(task_id, owned)
            return
        await session.execute(delete(TaskRow).where(TaskRow.id == task_id))
        await session.flush()

    async def add_spent(
        self, project_id: uuid.UUID, amount: Decimal, session: AsyncSession | None = None
    ) -> Decimal:
        if session is None:
            async with self._session_factory() as owned, owned.begin():
                return await self.add_spent(project_id, amount, owned)
        spent = await session.scalar(
            update(ProjectRow)
            .where(ProjectRow.id == project_id)
            .values(spent_usd=ProjectRow.spent_usd + amount, updated_at=func.now())
            .returning(ProjectRow.spent_usd)
        )
        if spent is None:
            raise LookupError(f"No Project {project_id}.")
        return cast(Decimal, spent)


def _task_view(row: TaskRow, depends_on: tuple[str, ...]) -> TaskView:
    return TaskView(
        task_id=row.id,
        key=row.key,
        title=row.title,
        description=row.description,
        role=row.role,
        required_capabilities=tuple(row.required_capabilities),
        acceptance_criteria=tuple(row.acceptance_criteria),
        depends_on=depends_on,
        write_paths=tuple(row.write_paths),
        suggested_workflow=row.suggested_workflow,
        reviewer_capability=row.reviewer_capability,
        priority=row.priority,
        estimated_cost_usd=row.estimated_cost_usd,
        resources=_JSON_OBJECT.validate_python(row.resource_request),
        status=cast(TaskStatus, row.status),
        blocked_reason=row.blocked_reason,
        review_cycles=row.review_cycles,
        max_review_cycles=row.max_review_cycles,
        conflict_count=row.conflict_count,
        attempt=row.attempt,
        agent_instance_id=row.agent_instance_id,
        workspace_id=row.workspace_id,
        session_id=row.session_id,
        ready_at=row.ready_at,
        started_at=row.started_at,
        completed_at=row.completed_at,
        review_findings=tuple(row.review_findings),
    )


class PostgresTaskContextProvider:
    """Supplies MultiAgent Manager assignment context from the Master Agent's own tables."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_task_context(self, task_id: uuid.UUID) -> TaskAssignmentContext:

        async with self._session_factory() as session:
            task = await session.get(TaskRow, task_id)
            if task is None:
                raise LookupError(f"No Task {task_id}.")
            project = await session.get(ProjectRow, task.project_id)
            if project is None:
                raise LookupError(f"No Project {task.project_id}.")
            plan = await session.scalar(
                select(ProjectPlanRow)
                .where(
                    ProjectPlanRow.project_id == task.project_id,
                    ProjectPlanRow.status == "approved",
                )
                .order_by(ProjectPlanRow.version.desc())
                .limit(1)
            )
            approved_version: uuid.UUID | None = None
            if plan is not None and isinstance(plan.roster, dict):
                entries = plan.roster.get("entries")
                if isinstance(entries, list):
                    for entry in entries:
                        if (
                            isinstance(entry, dict)
                            and entry.get("task_id") == str(task_id)
                            and isinstance(entry.get("agent_version_id"), str)
                        ):
                            try:
                                approved_version = uuid.UUID(entry["agent_version_id"])
                            except ValueError:
                                approved_version = None
                            break
            resources = dict(task.resource_request)
            resources["priority"] = task.priority
            return TaskAssignmentContext(
                project_id=task.project_id,
                task_id=task.id,
                role=task.role,
                project_max_concurrency=project.max_concurrency,
                title=task.title,
                acceptance_criteria=tuple(task.acceptance_criteria),
                write_paths=tuple(task.write_paths),
                task_resources=resources,
                required_capabilities=tuple(task.required_capabilities),
                suggested_workflow=task.suggested_workflow,
                approved_agent_version_id=approved_version,
            )
