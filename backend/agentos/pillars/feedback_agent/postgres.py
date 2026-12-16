"""PostgreSQL storage for evaluations and human feedback."""

import uuid

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.infrastructure.storage.postgres.models import EvaluationRow, HumanFeedbackRow
from agentos.pillars.feedback_agent.interface import (
    CheckResult,
    EvaluationView,
    Finding,
    Flag,
    HumanFeedbackInput,
    Verdict,
)
from agentos.pillars.feedback_agent.store import DuplicateEvaluationError, EvaluationRecord

_CHECKS = TypeAdapter(tuple[CheckResult, ...])
_FINDINGS = TypeAdapter(tuple[Finding, ...])
_FLAGS = TypeAdapter(tuple[Flag, ...])
_VERDICT: TypeAdapter[Verdict] = TypeAdapter(Verdict)


def _view(row: EvaluationRow) -> EvaluationView:
    violations = row.scope_report.get("violations", [])
    return EvaluationView(
        evaluation_id=row.id,
        task_id=row.task_id,
        workspace_id=row.workspace_id,
        agent_version_id=row.agent_version_id,
        attempt=row.attempt,
        verdict=_VERDICT.validate_python(row.verdict),
        flags=_FLAGS.validate_python(row.flags),
        evaluated_commit=row.evaluated_commit,
        check_results=_CHECKS.validate_python(row.check_results),
        scope_violations=tuple(str(path) for path in violations)
        if isinstance(violations, list)
        else (),
        findings=_FINDINGS.validate_python(row.findings),
        session_ids=tuple(row.session_ids),
        created_at=row.created_at,
    )


class PostgresEvaluationStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def find(
        self, task_id: uuid.UUID, attempt: int, session: AsyncSession | None = None
    ) -> EvaluationView | None:
        if session is None:
            async with self._session_factory() as owned_session:
                return await self.find(task_id, attempt, owned_session)
        row = await session.scalar(
            select(EvaluationRow).where(
                EvaluationRow.task_id == task_id, EvaluationRow.attempt == attempt
            )
        )
        return None if row is None else _view(row)

    async def save(self, record: EvaluationRecord, session: AsyncSession | None = None) -> None:
        if session is None:
            async with self._session_factory() as owned_session, owned_session.begin():
                await self.save(record, owned_session)
            return
        row = await session.get(EvaluationRow, record.evaluation_id)
        if row is None:
            row = EvaluationRow(id=record.evaluation_id)
            session.add(row)
        row.task_id = record.task_id
        row.workspace_id = record.workspace_id
        row.agent_version_id = record.agent_version_id
        row.attempt = record.attempt
        row.verdict = record.verdict
        row.flags = list(record.flags)
        row.evaluated_commit = record.evaluated_commit
        row.check_results = [result.model_dump(mode="json") for result in record.check_results]
        row.scope_report = {"violations": list(record.scope_violations)}
        row.findings = [finding.model_dump(mode="json") for finding in record.findings]
        row.session_ids = list(record.session_ids)
        try:
            await session.flush()
        except IntegrityError as error:
            if "uq_evaluations_task_id" in str(error.orig):
                raise DuplicateEvaluationError(
                    f"Task {record.task_id} attempt {record.attempt} is already stored."
                ) from error
            raise

    async def view(self, evaluation_id: uuid.UUID) -> EvaluationView | None:
        async with self._session_factory() as session:
            row = await session.get(EvaluationRow, evaluation_id)
            return None if row is None else _view(row)

    async def save_human_feedback(
        self, feedback_id: uuid.UUID, fb: HumanFeedbackInput, session: AsyncSession | None = None
    ) -> None:
        if session is None:
            async with self._session_factory() as owned_session, owned_session.begin():
                await self.save_human_feedback(feedback_id, fb, owned_session)
            return
        session.add(
            HumanFeedbackRow(
                id=feedback_id,
                target_type=fb.target_type,
                target_id=fb.target_id,
                rating=fb.rating,
                comment=fb.comment,
            )
        )
        await session.flush()
