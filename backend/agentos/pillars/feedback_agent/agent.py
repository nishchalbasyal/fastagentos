"""The Feedback Agent: checks, diff analysis and a read-only review, then a fixed-rule verdict."""

import uuid
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from agentos.core.ids import new_id
from agentos.infrastructure.checks import CheckRunner
from agentos.infrastructure.events.model import Event
from agentos.pillars.feedback_agent.checks import run_checks
from agentos.pillars.feedback_agent.diff_checks import analyse_diff
from agentos.pillars.feedback_agent.interface import (
    CheckResult,
    EvaluationConflictError,
    EvaluationRequest,
    EvaluationResult,
    EvaluationView,
    Finding,
    Flag,
    HumanFeedbackInput,
)
from agentos.pillars.feedback_agent.review import (
    REVIEW_OUTPUT_SCHEMA,
    REVIEW_SYSTEM_PROMPT,
    build_review_prompt,
    parse_review,
)
from agentos.pillars.feedback_agent.store import (
    DuplicateEvaluationError,
    EvaluationRecord,
    EvaluationStore,
)
from agentos.pillars.feedback_agent.verdict import ReviewOutcome, VerdictFacts, synthesize
from agentos.pillars.repo_manager.interface import DiffSummary, ScopeReport
from agentos.pillars.session_manager.interface import (
    SessionHandle,
    SessionResult,
    SessionSpec,
)

ACTOR = "feedback_agent"
_REVIEW_ATTEMPTS = 2


class _RepoQueries(Protocol):
    """The read-only part of the Repo Manager interface the Feedback Agent uses."""

    async def verify_scope(self, workspace_id: uuid.UUID) -> ScopeReport: ...

    async def diff(self, workspace_id: uuid.UUID) -> DiffSummary: ...


class _ReviewSessions(Protocol):
    """The part of the Session Manager interface the review uses."""

    async def start(self, spec: SessionSpec) -> SessionHandle: ...

    async def wait(self, session_id: uuid.UUID) -> SessionResult: ...


class _EventTransactionPort(Protocol):
    @property
    def session(self) -> AsyncSession | None: ...

    async def record(self, event: Event) -> object: ...


class _EventBusPort(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[_EventTransactionPort]: ...


@dataclass
class _Gathered:
    """Facts collected by one evaluation."""

    broke: list[str] = field(default_factory=list)
    violations: tuple[str, ...] = ()
    findings: list[Finding] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    check_results: tuple[CheckResult, ...] = ()
    required_failed: bool = False
    forbidden_content: bool = False
    review: ReviewOutcome = "unavailable"
    session_ids: list[uuid.UUID] = field(default_factory=list)


def _error_detail(stage: str, error: BaseException) -> str:
    return f"{stage} failed: {type(error).__name__}"


class FeedbackAgentService:
    def __init__(
        self,
        repo: _RepoQueries,
        sessions: _ReviewSessions,
        checks: CheckRunner,
        store: EvaluationStore,
        bus: _EventBusPort,
        review_model: str,
        review_budget_usd: Decimal,
        review_max_turns: int,
        review_timeout_s: float,
    ) -> None:
        self.repo = repo
        self.sessions = sessions
        self.checks = checks
        self.store = store
        self.bus = bus
        self.review_model = review_model
        self.review_budget_usd = review_budget_usd
        self.review_max_turns = review_max_turns
        self.review_timeout_s = review_timeout_s

    async def evaluate(self, req: EvaluationRequest) -> EvaluationResult:
        evaluation_id = new_id()
        stored = await self.store.find(req.task_id, req.attempt)
        if stored is not None:
            if stored.evaluated_commit != req.evaluated_commit:
                raise EvaluationConflictError(
                    f"Task {req.task_id} attempt {req.attempt} was evaluated at another commit."
                )
            if stored.verdict != "error":
                return EvaluationResult(
                    evaluation_id=stored.evaluation_id,
                    verdict=stored.verdict,
                    flags=stored.flags,
                    findings=stored.findings,
                    check_results=stored.check_results,
                )
            # An evaluator break never uses up the attempt: evaluate again, replacing the row.
            evaluation_id = stored.evaluation_id
        async with self.bus.transaction() as transaction:
            await transaction.record(
                Event(
                    type="feedback.evaluation.started",
                    actor=ACTOR,
                    project_id=req.project_id,
                    task_id=req.task_id,
                    payload={
                        "evaluation_id": str(evaluation_id),
                        "task_id": str(req.task_id),
                        "attempt": req.attempt,
                    },
                )
            )

        facts = _Gathered()
        summary = await self._scope_and_diff(req, facts)
        await self._checks(req, facts)
        # A likely secret is never sent to the model or stored in a Session; the verdict is
        # already needs_changes, so the review is skipped.
        if (
            summary is not None
            and not facts.broke
            and not facts.violations
            and not facts.forbidden_content
        ):
            await self._review(req, summary, facts)

        verdict = synthesize(
            VerdictFacts(
                evaluator_broke=bool(facts.broke),
                scope_violations=facts.violations,
                required_check_failed=facts.required_failed,
                review=facts.review,
                forbidden_content=facts.forbidden_content,
            )
        )
        flags = tuple(dict.fromkeys(facts.flags))
        record = EvaluationRecord(
            evaluation_id=evaluation_id,
            task_id=req.task_id,
            workspace_id=req.workspace_id,
            agent_version_id=req.agent_version_id,
            attempt=req.attempt,
            verdict=verdict,
            flags=flags,
            evaluated_commit=req.evaluated_commit,
            check_results=facts.check_results,
            scope_violations=facts.violations,
            findings=tuple(facts.findings),
            session_ids=tuple(facts.session_ids),
        )
        try:
            await self._store(req, record, flags)
        except DuplicateEvaluationError:
            # A concurrent evaluation of this attempt was stored first: its result stands.
            stored = await self.store.find(req.task_id, req.attempt)
            if stored is None or stored.evaluated_commit != req.evaluated_commit:
                raise EvaluationConflictError(
                    f"Task {req.task_id} attempt {req.attempt} was evaluated at another commit."
                ) from None
            return EvaluationResult(
                evaluation_id=stored.evaluation_id,
                verdict=stored.verdict,
                flags=stored.flags,
                findings=stored.findings,
                check_results=stored.check_results,
            )
        return EvaluationResult(
            evaluation_id=evaluation_id,
            verdict=verdict,
            flags=flags,
            findings=record.findings,
            check_results=record.check_results,
        )

    async def _store(
        self, req: EvaluationRequest, record: EvaluationRecord, flags: tuple[Flag, ...]
    ) -> None:
        evaluation_id, verdict = record.evaluation_id, record.verdict
        async with self.bus.transaction() as transaction:
            await self.store.save(record, transaction.session)
            await transaction.record(
                Event(
                    type="feedback.evaluation.completed",
                    actor=ACTOR,
                    project_id=req.project_id,
                    task_id=req.task_id,
                    payload={
                        "evaluation_id": str(evaluation_id),
                        "task_id": str(req.task_id),
                        "verdict": verdict,
                        "finding_count": len(record.findings),
                        "flags": list(flags),
                    },
                )
            )

    async def record_human_feedback(self, fb: HumanFeedbackInput) -> None:
        async with self.bus.transaction() as transaction:
            await self.store.save_human_feedback(new_id(), fb, transaction.session)
            await transaction.record(
                Event(
                    type="feedback.human_feedback.recorded",
                    actor=ACTOR,
                    payload={
                        "target": {"type": fb.target_type, "id": str(fb.target_id)},
                        "rating": fb.rating,
                    },
                )
            )

    async def evaluation_view(self, evaluation_id: uuid.UUID) -> EvaluationView:
        view = await self.store.view(evaluation_id)
        if view is None:
            raise LookupError(f"No evaluation {evaluation_id}.")
        return view

    async def _scope_and_diff(self, req: EvaluationRequest, facts: _Gathered) -> DiffSummary | None:
        try:
            scope = await self.repo.verify_scope(req.workspace_id)
            summary = await self.repo.diff(req.workspace_id)
        except Exception as error:  # an evaluator failure, never a Specialist failure
            self._broke(facts, _error_detail("repository query", error))
            return None
        facts.violations = scope.violations
        facts.findings += [
            Finding(kind="scope", status="violation", detail="outside the write scope", file=path)
            for path in scope.violations
        ]
        analysis = analyse_diff(summary.paths, summary.diff)
        facts.findings += analysis.findings
        if analysis.forbidden_content:
            facts.forbidden_content = True
            facts.flags.append("forbidden_content")
        return summary

    async def _checks(self, req: EvaluationRequest, facts: _Gathered) -> None:
        outcome = await run_checks(self.checks, req.workspace_id, req.checks)
        facts.check_results = outcome.results
        facts.required_failed = outcome.required_failed
        facts.flags += outcome.flags
        facts.findings += [
            Finding(kind="check", status=result.status, detail=f"{result.name}: {result.summary}")
            for result in outcome.results
            if result.status != "passed"
        ]
        if outcome.evaluator_broke:
            self._broke(facts, "a required check crashed twice")

    async def _review(self, req: EvaluationRequest, summary: DiffSummary, facts: _Gathered) -> None:
        prompt = build_review_prompt(req.acceptance_criteria, summary.paths, summary.diff)
        if prompt.truncated:
            facts.flags.append("diff_truncated")
        spec = SessionSpec(
            project_id=req.project_id,
            task_id=req.task_id,
            role="feedback_review",
            prompt=prompt.text,
            system_prompt=REVIEW_SYSTEM_PROMPT,
            output_schema=REVIEW_OUTPUT_SCHEMA,
            model=self.review_model,
            max_turns=self.review_max_turns,
            budget_usd=self.review_budget_usd,
            timeout_s=self.review_timeout_s,
        )
        for _ in range(_REVIEW_ATTEMPTS):
            try:
                handle = await self.sessions.start(spec)
                facts.session_ids.append(handle.session_id)
                result = await self.sessions.wait(handle.session_id)
            except Exception as error:
                self._broke(facts, _error_detail("review session", error))
                return
            if result.status == "budget_exhausted":
                break
            if result.status != "completed":
                self._broke(facts, f"review session ended {result.status}")
                return
            findings = parse_review(result.structured_output, req.acceptance_criteria)
            if findings is not None:
                facts.findings += findings
                rejected = any(finding.status == "not_met" for finding in findings)
                facts.review = "rejected" if rejected else "accepted"
                return
        facts.review = "unavailable"
        facts.flags.append("review_unavailable")
        facts.findings.append(
            Finding(kind="evaluator", status="review_unavailable", detail="no valid review")
        )

    @staticmethod
    def _broke(facts: _Gathered, detail: str) -> None:
        facts.broke.append(detail)
        facts.findings.append(Finding(kind="evaluator", status="error", detail=detail))
