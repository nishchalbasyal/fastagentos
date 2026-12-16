"""Persistence port for evaluations and human feedback."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from agentos.pillars.feedback_agent.interface import (
    CheckResult,
    EvaluationView,
    Finding,
    Flag,
    HumanFeedbackInput,
    Verdict,
)


class DuplicateEvaluationError(Exception):
    """Another evaluation of the same `(task_id, attempt)` was stored first."""


@dataclass(frozen=True)
class EvaluationRecord:
    """One evaluation as it is written; `save` inserts it or replaces the row with its id."""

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

    def view(self, created_at: datetime | None = None) -> EvaluationView:
        return EvaluationView(
            evaluation_id=self.evaluation_id,
            task_id=self.task_id,
            workspace_id=self.workspace_id,
            agent_version_id=self.agent_version_id,
            attempt=self.attempt,
            verdict=self.verdict,
            flags=self.flags,
            evaluated_commit=self.evaluated_commit,
            check_results=self.check_results,
            scope_violations=self.scope_violations,
            findings=self.findings,
            session_ids=self.session_ids,
            created_at=created_at or datetime.now(UTC),
        )


class EvaluationStore(Protocol):
    async def find(
        self, task_id: uuid.UUID, attempt: int, session: AsyncSession | None = None
    ) -> EvaluationView | None: ...

    async def save(self, record: EvaluationRecord, session: AsyncSession | None = None) -> None: ...

    async def view(self, evaluation_id: uuid.UUID) -> EvaluationView | None: ...

    async def save_human_feedback(
        self, feedback_id: uuid.UUID, fb: HumanFeedbackInput, session: AsyncSession | None = None
    ) -> None: ...
