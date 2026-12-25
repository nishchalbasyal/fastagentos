"""Public Master Agent types and protocol."""

import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

ProjectStatus = Literal[
    "draft",
    "discovery",
    "planning",
    "awaiting_plan_approval",
    "executing",
    "paused",
    "reviewing",
    "completed",
    "cancelled",
    "failed",
]
QuestionState = Literal["open", "answered", "skipped"]
PlanStatus = Literal["proposed", "approved", "rejected", "superseded"]
PlanDecision = Literal["approve", "reject"]
TaskStatus = Literal[
    "pending",
    "ready",
    "running",
    "in_review",
    "needs_changes",
    "awaiting_approval",
    "blocked",
    "done",
    "failed",
    "cancelled",
]
type ProjectId = uuid.UUID
type PlanId = uuid.UUID
type TaskId = uuid.UUID


class IllegalTransitionError(Exception):
    """A Project status change that docs/AGENT_LIFECYCLE.md §2 does not allow."""

    def __init__(self, current: ProjectStatus, target: ProjectStatus) -> None:
        super().__init__(f"A Project cannot move from {current!r} to {target!r}.")
        self.current = current
        self.target = target


class ProjectNotFoundError(Exception):
    """No Project has this id."""


class RepositoryNotReadyError(Exception):
    """The Project's repository is not a clean git repository; the Project stays `draft`."""

    def __init__(self, project_id: uuid.UUID, reason: str) -> None:
        super().__init__(f"Project {project_id} stays in draft: {reason}")
        self.project_id = project_id
        self.reason = reason


class DiscoveryFailedError(Exception):
    """Discovery produced no valid questions after its retry; the Project stays in `discovery`."""

    def __init__(self, project_id: uuid.UUID, reason: str) -> None:
        super().__init__(f"Discovery for Project {project_id} failed: {reason}")
        self.project_id = project_id
        self.reason = reason


class DiscoveryStateError(Exception):
    """Discovery cannot run now: the Project is not in `discovery`, or already has questions."""


class AnswerRejectedError(Exception):
    """An answer names a question this Project does not have, or arrives outside discovery."""


class PlanningFailedError(Exception):
    """Planning produced no valid Plan after its bounded retries; the Project stays `planning`."""

    def __init__(self, project_id: uuid.UUID, reasons: tuple[str, ...]) -> None:
        self.project_id = project_id
        self.reasons = reasons
        super().__init__(
            f"Planning for Project {project_id} failed: {'; '.join(reasons) or 'no valid plan'}"
        )


class PlanStateError(Exception):
    """Planning or plan approval cannot run now: the Project or Plan is in another state."""


class PlanNotFoundError(Exception):
    """No Plan has this id, or the Project has no Plan."""


class TaskNotFoundError(Exception):
    """No Task has this id in the current Plan."""


class PlanEditError(Exception):
    """A requested change to a proposed Plan is invalid."""


class ApprovalBlockedError(Exception):
    """The Plan cannot be approved while the proposed Workforce has gaps."""

    def __init__(self, gaps: tuple[str, ...]) -> None:
        self.gaps = gaps
        super().__init__(
            "The Plan cannot be approved while these capabilities have no Specialist: "
            + ", ".join(gaps)
        )


class ProvisioningFailedError(Exception):
    """The Plan is approved, but recruiting its Workforce or preparing its repository failed.

    The approval stands and the Project stays `executing`; an escalation is recorded, and the
    next `tick()` retries only the step that failed before it dispatches any Task.
    """

    def __init__(self, project_id: uuid.UUID, step: str, reason: str) -> None:
        super().__init__(f"Project {project_id}: {step} failed: {reason}")
        self.project_id = project_id
        self.step = step
        self.reason = reason


class TaskChangedError(Exception):
    """A Task's stored status is no longer the one the caller read; nothing was saved."""

    def __init__(self, task_id: uuid.UUID, expected: str, actual: str) -> None:
        super().__init__(f"Task {task_id} is {actual!r}, not {expected!r}.")
        self.task_id = task_id
        self.expected = expected
        self.actual = actual


class ProjectRequest(BaseModel, frozen=True):
    name: str = Field(min_length=1, max_length=200)
    goal: str = Field(min_length=1)
    repo_path: str = Field(min_length=1)
    base_branch: str = Field(min_length=1)
    budget_usd: Decimal = Field(gt=0)

    @model_validator(mode="after")
    def _absolute_repo_path(self) -> Self:
        # Either platform's absolute form; `C:foo` (drive-relative) is not absolute.
        path = self.repo_path
        if not (PurePosixPath(path).is_absolute() or PureWindowsPath(path).is_absolute()):
            raise ValueError("repo_path must be an absolute path")
        return self

    @model_validator(mode="after")
    def _non_blank_text(self) -> Self:
        if not self.name.strip() or not self.goal.strip():
            raise ValueError("name and goal must not be blank")
        return self


class DiscoveryAnswer(BaseModel, frozen=True):
    """The user's answer to one question, or `skip=True` to skip it."""

    question_id: uuid.UUID
    answer: str | None = None
    skip: bool = False

    @model_validator(mode="after")
    def _answer_or_skip(self) -> Self:
        has_answer = self.answer is not None and self.answer.strip() != ""
        if has_answer == self.skip:
            raise ValueError("give either a non-blank answer or skip=True, not both or neither")
        return self


class DiscoveryQuestionView(BaseModel, frozen=True):
    question_id: uuid.UUID
    ordinal: int
    question: str
    rationale: str | None
    state: QuestionState
    answer: str | None
    answered_at: datetime | None
    skipped_at: datetime | None


class ProjectView(BaseModel, frozen=True):
    project_id: uuid.UUID
    name: str
    slug: str
    goal: str
    repo_path: str
    base_branch: str
    status: ProjectStatus
    budget_usd: Decimal
    spent_usd: Decimal = Decimal(0)
    max_concurrency: int | None = None
    questions: tuple[DiscoveryQuestionView, ...] = ()


class MilestoneDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=1)
    description: str | None = None


class TaskDraft(BaseModel):
    """One Task proposed by the model; code validates it before it is stored."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str | None = None
    role: str = Field(min_length=1)
    required_capabilities: tuple[str, ...] = Field(min_length=1)
    acceptance_criteria: tuple[str, ...] = Field(min_length=1)
    depends_on: tuple[str, ...] = ()
    write_paths: tuple[str, ...] = ()
    suggested_workflow: str | None = None
    reviewer_capability: str = Field(min_length=1)
    estimated_cost_usd: Decimal = Field(ge=0)
    priority: int = Field(default=50, ge=0, le=100)
    resources: dict[str, JsonValue] = Field(default_factory=dict)


class PlanDraft(BaseModel):
    """A validated model proposal for a Project Plan."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    summary: str = Field(min_length=1)
    milestones: tuple[MilestoneDraft, ...] = ()
    tasks: tuple[TaskDraft, ...] = Field(min_length=1)


class MilestoneView(BaseModel, frozen=True):
    milestone_id: uuid.UUID
    ordinal: int
    title: str
    description: str | None = None


class TaskView(BaseModel, frozen=True):
    task_id: uuid.UUID
    key: str
    title: str
    description: str | None = None
    role: str
    required_capabilities: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...]
    depends_on: tuple[str, ...] = ()
    write_paths: tuple[str, ...] = ()
    suggested_workflow: str | None = None
    reviewer_capability: str | None = None
    priority: int = 50
    estimated_cost_usd: Decimal = Decimal(0)
    resources: dict[str, JsonValue] = Field(default_factory=dict)
    status: TaskStatus = "pending"
    blocked_reason: str | None = None
    review_cycles: int = 0
    max_review_cycles: int = 3
    conflict_count: int = 0
    attempt: int = 0
    review_findings: tuple[str, ...] = ()
    agent_instance_id: uuid.UUID | None = None
    workspace_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    ready_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class PlanRosterEntryView(BaseModel, frozen=True):
    task_id: uuid.UUID
    agent_version_id: uuid.UUID | None = None
    role: str | None = None
    capabilities: tuple[str, ...] = ()
    uncovered_capabilities: tuple[str, ...] = ()
    permissions: dict[str, JsonValue] = Field(default_factory=dict)


class PlanRosterView(BaseModel, frozen=True):
    roster_version: int = 1
    entries: tuple[PlanRosterEntryView, ...] = ()
    gaps: tuple[str, ...] = ()
    rejected_by_task: dict[str, tuple[uuid.UUID, ...]] = Field(default_factory=dict)


class PlanView(BaseModel, frozen=True):
    plan_id: uuid.UUID
    project_id: uuid.UUID
    version: int
    status: PlanStatus
    summary: str
    milestones: tuple[MilestoneView, ...] = ()
    tasks: tuple[TaskView, ...] = ()
    budget_estimate_usd: Decimal
    flagged_capabilities: tuple[str, ...] = ()
    roster: PlanRosterView | None = None
    created_by_session_id: uuid.UUID | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    workforce_recruited_at: datetime | None = None
    repository_prepared_at: datetime | None = None


class TaskEdit(BaseModel):
    """A user's edit to one Task before Plan approval; omitted fields stay unchanged."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str | None = None
    description: str | None = None
    role: str | None = None
    required_capabilities: tuple[str, ...] | None = None
    acceptance_criteria: tuple[str, ...] | None = None
    depends_on: tuple[str, ...] | None = None
    write_paths: tuple[str, ...] | None = None
    suggested_workflow: str | None = None
    reviewer_capability: str | None = None
    estimated_cost_usd: Decimal | None = None
    priority: int | None = None
    resources: dict[str, JsonValue] | None = None


class ApprovalRecord(BaseModel, frozen=True):
    """The exact Plan and Roster versions the user approved, with the Project budget."""

    project_id: uuid.UUID
    plan_id: uuid.UUID
    plan_version: int
    roster_version: int
    budget_usd: Decimal
    budget_estimate_usd: Decimal
    approved_at: datetime
    roster: PlanRosterView
    decision_note: str | None = None


class TickResult(BaseModel, frozen=True):
    project_id: uuid.UUID
    project_status: ProjectStatus
    dispatched: tuple[uuid.UUID, ...] = ()
    completed: tuple[uuid.UUID, ...] = ()
    retried: tuple[uuid.UUID, ...] = ()
    blocked: tuple[uuid.UUID, ...] = ()
    escalated: bool = False
    reason: str | None = None


class MasterAgent(Protocol):
    """The Master Agent (CORE_PILLARS.md §5)."""

    async def start_project(self, req: ProjectRequest) -> ProjectId: ...

    async def retry_discovery(self, project_id: ProjectId) -> None: ...

    async def submit_answers(
        self, project_id: ProjectId, answers: list[DiscoveryAnswer]
    ) -> ProjectView: ...

    async def propose_plan(self, project_id: ProjectId) -> PlanView: ...

    async def plan_view(self, project_id: ProjectId) -> PlanView: ...

    async def edit_task(
        self, project_id: ProjectId, task_id: TaskId, edit: TaskEdit
    ) -> PlanView: ...

    async def remove_task(self, project_id: ProjectId, task_id: TaskId) -> PlanView: ...

    async def reject_specialist(
        self, project_id: ProjectId, task_id: TaskId, agent_version_id: uuid.UUID
    ) -> PlanView: ...

    async def decide_plan(
        self,
        project_id: ProjectId,
        plan_id: PlanId,
        decision: PlanDecision,
        decision_note: str | None = None,
    ) -> ApprovalRecord | None: ...

    async def approval_record(self, project_id: ProjectId) -> ApprovalRecord | None: ...

    async def tick(self, project_id: ProjectId) -> TickResult: ...

    async def project_view(self, project_id: ProjectId) -> ProjectView: ...
