"""Public Feedback Agent types and protocol."""

import uuid
from datetime import datetime
from typing import Literal, Protocol, Self

from pydantic import BaseModel, Field, model_validator

Verdict = Literal["pass", "needs_changes", "fail", "error"]
Flag = Literal[
    "review_unavailable",
    "forbidden_content",
    "check_unavailable",
    "diff_truncated",
    "flaky",
]
FeedbackTarget = Literal["task", "evaluation", "session", "agent_version"]
type EvaluationId = uuid.UUID


class EvaluationConflictError(Exception):
    """The same Task attempt was already evaluated at a different commit."""


class CheckRequest(BaseModel, frozen=True):
    """A check command the caller asks the Feedback Agent to run."""

    name: str = Field(min_length=1)
    command: str = Field(min_length=1)
    required: bool = True


class EvaluationRequest(BaseModel, frozen=True):
    """What to evaluate: one attempt of one Task in one Workspace."""

    project_id: uuid.UUID
    task_id: uuid.UUID
    workspace_id: uuid.UUID
    agent_version_id: uuid.UUID
    evaluated_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    acceptance_criteria: tuple[str, ...] = Field(min_length=1)
    checks: tuple[CheckRequest, ...] = ()
    attempt: int = Field(ge=1)

    @model_validator(mode="after")
    def _distinct_criteria_and_checks(self) -> Self:
        if len(set(self.acceptance_criteria)) != len(self.acceptance_criteria):
            raise ValueError("acceptance criteria must be distinct")
        names = [check.name for check in self.checks]
        if len(set(names)) != len(names):
            raise ValueError("check names must be distinct")
        return self


class Finding(BaseModel, frozen=True):
    """One piece of evidence behind a verdict."""

    kind: Literal["criterion", "check", "scope", "diff", "evaluator"]
    status: str
    detail: str
    criterion: str | None = None
    file: str | None = None
    line: int | None = None


class CheckResult(BaseModel, frozen=True):
    """The outcome of one requested check after the retry rules."""

    name: str
    command: str
    required: bool
    status: Literal["passed", "failed", "flaky", "crashed", "unavailable"]
    exit_code: int | None
    duration_ms: int
    summary: str
    runs: int


class EvaluationResult(BaseModel, frozen=True):
    evaluation_id: uuid.UUID
    verdict: Verdict
    flags: tuple[Flag, ...] = ()
    findings: tuple[Finding, ...] = ()
    check_results: tuple[CheckResult, ...] = ()


class HumanFeedbackInput(BaseModel, frozen=True):
    """A person's rating or comment on a Task, evaluation, Session or Agent version."""

    target_type: FeedbackTarget
    target_id: uuid.UUID
    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = None

    @model_validator(mode="after")
    def _rating_or_comment(self) -> Self:
        if self.rating is None and not self.comment:
            raise ValueError("human feedback needs a rating or a comment")
        return self


class EvaluationView(BaseModel, frozen=True):
    """A stored evaluation, as recorded."""

    evaluation_id: uuid.UUID
    task_id: uuid.UUID
    workspace_id: uuid.UUID | None
    agent_version_id: uuid.UUID
    attempt: int
    verdict: Verdict
    flags: tuple[Flag, ...]
    evaluated_commit: str
    check_results: tuple[CheckResult, ...]
    scope_violations: tuple[str, ...]
    findings: tuple[Finding, ...]
    session_ids: tuple[uuid.UUID, ...]
    created_at: datetime


class FeedbackAgent(Protocol):
    async def evaluate(self, req: EvaluationRequest) -> EvaluationResult: ...

    async def record_human_feedback(self, fb: HumanFeedbackInput) -> None: ...

    async def evaluation_view(self, evaluation_id: EvaluationId) -> EvaluationView: ...
