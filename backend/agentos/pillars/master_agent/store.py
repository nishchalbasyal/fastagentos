"""Persistence port for Projects and their discovery questions.

Every method takes the caller's database session (the event bus transaction's), so a status
change, the rows it touches and its event commit together (ADR 0004). `None` opens a session
of the store's own, for reads.
"""

import uuid
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol

from pydantic import JsonValue
from sqlalchemy.ext.asyncio import AsyncSession

from agentos.pillars.master_agent.interface import (
    DiscoveryAnswer,
    PlanDraft,
    PlanStatus,
    PlanView,
    ProjectStatus,
    ProjectView,
    TaskStatus,
    TaskView,
)

type ProvisioningStep = Literal["workforce", "repository"]


@dataclass(frozen=True)
class ProjectRecord:
    """A new Project as it is written, in status `draft`."""

    project_id: uuid.UUID
    name: str
    slug: str
    goal: str
    repo_path: str
    base_branch: str
    budget_usd: Decimal


@dataclass(frozen=True)
class NewQuestion:
    question_id: uuid.UUID
    ordinal: int
    question: str
    rationale: str | None


@dataclass(frozen=True)
class NewMilestone:
    milestone_id: uuid.UUID
    ordinal: int
    title: str
    description: str | None


@dataclass(frozen=True)
class NewTask:
    task_id: uuid.UUID
    key: str
    title: str
    description: str | None
    role: str
    required_capabilities: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    depends_on: tuple[str, ...]
    write_paths: tuple[str, ...]
    suggested_workflow: str | None
    reviewer_capability: str
    priority: int
    estimated_cost_usd: Decimal
    resources: dict[str, JsonValue]
    max_review_cycles: int = 3


@dataclass(frozen=True)
class NewPlan:
    plan_id: uuid.UUID
    project_id: uuid.UUID
    version: int
    summary: str
    plan: PlanDraft
    budget_estimate_usd: Decimal
    flagged_capabilities: tuple[str, ...]
    created_by_session_id: uuid.UUID | None
    milestones: tuple[NewMilestone, ...]
    tasks: tuple[NewTask, ...]


class ProjectStore(Protocol):
    async def create(self, record: ProjectRecord, session: AsyncSession | None = None) -> None: ...

    async def status(
        self,
        project_id: uuid.UUID,
        session: AsyncSession | None = None,
        *,
        for_update: bool = False,
    ) -> ProjectStatus | None:
        """The Project's status, or None if it does not exist; `for_update` locks the row."""
        ...

    async def set_status(
        self, project_id: uuid.UUID, status: ProjectStatus, session: AsyncSession | None = None
    ) -> None: ...

    async def add_questions(
        self,
        project_id: uuid.UUID,
        questions: Sequence[NewQuestion],
        session: AsyncSession | None = None,
    ) -> None: ...

    async def record_answer(
        self, project_id: uuid.UUID, answer: DiscoveryAnswer, session: AsyncSession | None = None
    ) -> bool:
        """Store an answer or a skip, replacing an earlier one; False if no such question."""
        ...

    async def view(
        self, project_id: uuid.UUID, session: AsyncSession | None = None
    ) -> ProjectView | None: ...

    async def save_plan(self, plan: NewPlan, session: AsyncSession | None = None) -> None: ...

    async def plan(
        self,
        project_id: uuid.UUID,
        session: AsyncSession | None = None,
        *,
        for_update: bool = False,
    ) -> PlanView | None:
        """The Project's latest Plan, if any; `for_update` locks the plan row."""
        ...

    async def plan_by_id(
        self, plan_id: uuid.UUID, session: AsyncSession | None = None
    ) -> PlanView | None: ...

    async def save_plan_snapshot(
        self,
        plan_id: uuid.UUID,
        summary: str,
        plan: PlanDraft,
        budget_estimate_usd: Decimal,
        flagged_capabilities: tuple[str, ...],
        session: AsyncSession | None = None,
    ) -> None: ...

    async def save_plan_roster(
        self,
        plan_id: uuid.UUID,
        roster: dict[str, JsonValue] | None,
        session: AsyncSession | None = None,
    ) -> None: ...

    async def decide_plan(
        self,
        plan_id: uuid.UUID,
        status: PlanStatus,
        decision_note: str | None,
        decided_at: datetime | None,
        session: AsyncSession | None = None,
    ) -> None: ...

    async def task(
        self, task_id: uuid.UUID, session: AsyncSession | None = None
    ) -> TaskView | None: ...

    async def save_task(
        self,
        task: TaskView,
        session: AsyncSession | None = None,
        *,
        expected_status: TaskStatus | None = None,
    ) -> None:
        """Update an existing Task row and its dependencies by keys.

        With `expected_status`, the row is locked first and TaskChangedError is raised, with
        nothing written, if its stored status is another one (someone else moved the Task).
        """
        ...

    async def mark_provisioned(
        self,
        plan_id: uuid.UUID,
        step: ProvisioningStep,
        at: datetime,
        session: AsyncSession | None = None,
    ) -> None:
        """Record that one post-approval step of the Plan finished."""
        ...

    def tick_lock(self, project_id: uuid.UUID) -> AbstractAsyncContextManager[bool]:
        """Hold the Project's scheduling lock; yields False, at once, if another holder has it."""
        ...

    async def delete_task(
        self, task_id: uuid.UUID, session: AsyncSession | None = None
    ) -> None: ...

    async def add_spent(
        self, project_id: uuid.UUID, amount: Decimal, session: AsyncSession | None = None
    ) -> Decimal:
        """Add `amount` to the Project's spent total and return the new total."""
        ...
