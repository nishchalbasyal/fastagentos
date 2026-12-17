"""Public Master Agent types and protocol."""

import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal, Protocol, Self

from pydantic import BaseModel, Field, model_validator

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
type ProjectId = uuid.UUID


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
    questions: tuple[DiscoveryQuestionView, ...] = ()


class MasterAgent(Protocol):
    """The discovery part of the Master Agent (CORE_PILLARS.md §5); planning comes in #63."""

    async def start_project(self, req: ProjectRequest) -> ProjectId: ...

    async def retry_discovery(self, project_id: ProjectId) -> None: ...

    async def submit_answers(
        self, project_id: ProjectId, answers: list[DiscoveryAnswer]
    ) -> ProjectView: ...

    async def project_view(self, project_id: ProjectId) -> ProjectView: ...
