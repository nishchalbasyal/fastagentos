"""The Master Agent, discovery part: goal → clarifying questions → answers (ADR 0004).

Status changes go through `check_transition`; each one is written together with its
`master.project.state_changed` event in one event-bus transaction. The model only proposes
questions; code validates them before they are stored.
"""

import re
import unicodedata
import uuid
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from decimal import Decimal
from pathlib import Path
from typing import Final, NoReturn, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from agentos.core.clock import utc_now
from agentos.core.ids import new_id
from agentos.infrastructure.events.model import Event
from agentos.pillars.feedback_agent.interface import (
    EvaluationRequest,
    EvaluationResult,
    Finding,
)
from agentos.pillars.master_agent.approval import (
    apply_task_edit,
    draft_from_plan_view,
    estimated_cost,
    gaps_from_entries,
    roster_entry_view,
    roster_view_from_proposal,
    task_view_from_draft,
)
from agentos.pillars.master_agent.discovery import (
    DISCOVERY_OUTPUT_SCHEMA,
    DISCOVERY_SYSTEM_PROMPT,
    ParsedQuestion,
    build_discovery_prompt,
    parse_questions,
)
from agentos.pillars.master_agent.execution import (
    build_worker_prompt,
    check_task_transition,
    dependencies_done,
    ready_tasks,
)
from agentos.pillars.master_agent.interface import (
    AnswerRejectedError,
    ApprovalBlockedError,
    ApprovalRecord,
    DiscoveryAnswer,
    DiscoveryFailedError,
    DiscoveryStateError,
    PlanDecision,
    PlanDraft,
    PlanEditError,
    PlanningFailedError,
    PlanNotFoundError,
    PlanRosterView,
    PlanStateError,
    PlanView,
    ProjectId,
    ProjectNotFoundError,
    ProjectRequest,
    ProjectStatus,
    ProjectView,
    ProvisioningFailedError,
    RepositoryNotReadyError,
    TaskChangedError,
    TaskEdit,
    TaskNotFoundError,
    TaskStatus,
    TaskView,
    TickResult,
)
from agentos.pillars.master_agent.planning import (
    MAX_PLAN_ATTEMPTS,
    PLANNING_OUTPUT_SCHEMA,
    PLANNING_SYSTEM_PROMPT,
    build_planning_prompt,
    parse_plan,
    task_capabilities,
    validate_plan,
)
from agentos.pillars.master_agent.state_machine import check_transition
from agentos.pillars.master_agent.store import (
    NewMilestone,
    NewPlan,
    NewQuestion,
    NewTask,
    ProjectRecord,
    ProjectStore,
)
from agentos.pillars.multi_agent_manager.interface import (
    AgentInstanceRef,
    ApprovedTaskRoster,
    Assignment,
    TaskRequirement,
    TaskRosterEntry,
    TaskRosterProposal,
    WorkerSpec,
)
from agentos.pillars.repo_manager.interface import (
    IntegrationResult,
    RepoInspection,
    RepositoryRef,
    Workspace,
)
from agentos.pillars.session_manager.interface import SessionHandle, SessionResult, SessionSpec

ACTOR: Final = "master_agent"
STATE_CHANGED: Final = "master.project.state_changed"
QUESTIONS_POSTED: Final = "master.discovery.questions_posted"
PLAN_PROPOSED: Final = "master.plan.proposed"
PLAN_DECIDED: Final = "master.plan.decided"
PLAN_VALIDATION_FAILED: Final = "master.plan.validation_failed"
TASK_STATE_CHANGED: Final = "master.task.state_changed"
TASK_DISPATCHED: Final = "master.task.dispatched"
PROJECT_ESCALATED: Final = "master.project.escalated"
TASK_EDITED: Final = "master.plan.task_edited"
TASK_REMOVED: Final = "master.plan.task_removed"
SPECIALIST_REJECTED: Final = "master.plan.specialist_rejected"
ANOTHER_TICK: Final = "another tick is running for this Project"
_MAX_FINDINGS: Final = 20
# Finding statuses that ask nothing of the next attempt.
_SETTLED_FINDINGS: Final = frozenset({"met", "passed", "info"})
_DISCOVERY_ATTEMPTS: Final = 2
_SLUG_MAX: Final = 40


class _RepoInspector(Protocol):
    """The read-only part of the Repo Manager interface discovery uses."""

    async def inspect(self, repo_path: Path, base_branch: str) -> RepoInspection: ...


class _DiscoverySessions(Protocol):
    async def start(self, spec: SessionSpec) -> SessionHandle: ...

    async def wait(self, session_id: uuid.UUID) -> SessionResult: ...


class _EventTransactionPort(Protocol):
    @property
    def session(self) -> AsyncSession | None: ...

    async def record(self, event: Event) -> object: ...


class _EventBusPort(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[_EventTransactionPort]: ...


class _RosterManager(Protocol):
    async def propose_task_roster(
        self, plan: tuple[TaskRequirement, ...]
    ) -> TaskRosterProposal: ...

    async def recruit_task_roster(
        self, project_id: uuid.UUID, roster: ApprovedTaskRoster
    ) -> list[AgentInstanceRef]: ...

    async def assign(self, task_id: uuid.UUID) -> Assignment: ...

    async def worker_spec(self, instance_id: uuid.UUID, task_id: uuid.UUID) -> WorkerSpec: ...

    async def release(self, instance_id: uuid.UUID) -> None: ...


class _RepoPreparer(Protocol):
    async def prepare(
        self, project_id: uuid.UUID, repo_path: Path, base_branch: str, slug: str
    ) -> RepositoryRef: ...


class _ExecutionRepo(Protocol):
    async def create_workspace(
        self, project_id: uuid.UUID, task_id: uuid.UUID, write_paths: list[str]
    ) -> Workspace: ...

    async def snapshot(self, workspace_id: uuid.UUID, message: str) -> str | None: ...

    async def integrate(self, workspace_id: uuid.UUID) -> IntegrationResult: ...

    async def remove_workspace(self, workspace_id: uuid.UUID) -> Workspace: ...


class _FeedbackEvaluator(Protocol):
    async def evaluate(self, req: EvaluationRequest) -> EvaluationResult: ...


def make_slug(name: str, project_id: uuid.UUID) -> str:
    """A branch-safe slug: ASCII words from the name, then 8 hex digits of the id."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    words = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:_SLUG_MAX].strip("-")
    return f"{words or 'project'}-{project_id.hex[-8:]}"


def _state_event(
    project_id: uuid.UUID, current: ProjectStatus | None, target: ProjectStatus, reason: str
) -> Event:
    return Event(
        type=STATE_CHANGED,
        actor=ACTOR,
        project_id=project_id,
        payload={"from": current, "to": target, "reason": reason},
    )


def _finding_lines(findings: Sequence[Finding]) -> tuple[str, ...]:
    """The findings a next attempt must act on, one line each; passes and notes are dropped."""
    lines: list[str] = []
    for finding in findings:
        if finding.status in _SETTLED_FINDINGS:
            continue
        where = finding.criterion or (
            f"{finding.file}:{finding.line}" if finding.file and finding.line else finding.file
        )
        line = f"{where}: {finding.detail}" if where else finding.detail
        if line not in lines:
            lines.append(line)
    return tuple(lines[:_MAX_FINDINGS])


def _repository_problem(inspection: RepoInspection) -> str | None:
    changed = sum(len(paths) for paths in inspection.dirty.values())
    if changed:
        return f"the repository has {changed} uncommitted change(s); commit or stash them"
    return None


class MasterAgentService:
    def __init__(
        self,
        repo: _RepoInspector,
        sessions: _DiscoverySessions,
        store: ProjectStore,
        bus: _EventBusPort,
        discovery_model: str,
        discovery_budget_usd: Decimal,
        discovery_max_turns: int,
        discovery_timeout_s: float,
        planning_model: str | None = None,
        planning_budget_usd: Decimal = Decimal("0.50"),
        planning_max_turns: int = 4,
        planning_timeout_s: float = 120.0,
        plan_max_attempts: int = MAX_PLAN_ATTEMPTS,
        roster_manager: _RosterManager | None = None,
        repo_preparer: _RepoPreparer | None = None,
        execution_repo: _ExecutionRepo | None = None,
        feedback: _FeedbackEvaluator | None = None,
        worker_model: str = "worker-model",
        worker_budget_usd: Decimal = Decimal("1.00"),
        worker_max_turns: int = 20,
        worker_timeout_s: float = 300.0,
    ) -> None:
        self.repo = repo
        self.sessions = sessions
        self.store = store
        self.bus = bus
        self.discovery_model = discovery_model
        self.discovery_budget_usd = discovery_budget_usd
        self.discovery_max_turns = discovery_max_turns
        self.discovery_timeout_s = discovery_timeout_s
        self.planning_model = planning_model or discovery_model
        self.planning_budget_usd = planning_budget_usd
        self.planning_max_turns = planning_max_turns
        self.planning_timeout_s = planning_timeout_s
        self.plan_max_attempts = plan_max_attempts
        self.roster_manager = roster_manager
        self.repo_preparer = repo_preparer
        self.execution_repo = execution_repo
        self.feedback = feedback
        self.worker_model = worker_model
        self.worker_budget_usd = worker_budget_usd
        self.worker_max_turns = worker_max_turns
        self.worker_timeout_s = worker_timeout_s

    async def start_project(self, req: ProjectRequest) -> ProjectId:
        """Create the Project, check its repository, then ask the clarifying questions.

        Raises RepositoryNotReadyError (the Project stays `draft`) or DiscoveryFailedError
        (it stays `discovery`); both carry the new Project's id, for `retry_discovery`.
        """
        project_id = new_id()
        record = ProjectRecord(
            project_id=project_id,
            name=req.name.strip(),
            slug=make_slug(req.name, project_id),
            goal=req.goal.strip(),
            repo_path=req.repo_path,
            base_branch=req.base_branch,
            budget_usd=req.budget_usd,
        )
        async with self.bus.transaction() as tx:
            await self.store.create(record, tx.session)
            await tx.record(_state_event(project_id, None, "draft", "created"))
        await self._leave_draft(project_id, req.repo_path, req.base_branch)
        await self._discover(project_id)
        return project_id

    async def retry_discovery(self, project_id: ProjectId) -> None:
        """Retry a stalled Project: re-inspect a `draft` one, or re-ask a `discovery` one."""
        view = await self._view(project_id)
        if view.status == "draft":
            await self._leave_draft(project_id, view.repo_path, view.base_branch)
        elif view.status != "discovery" or view.questions:
            raise DiscoveryStateError(
                f"Project {project_id} is not waiting for discovery (status {view.status})."
            )
        await self._discover(project_id)

    async def submit_answers(
        self, project_id: ProjectId, answers: list[DiscoveryAnswer]
    ) -> ProjectView:
        """Record answers and skips, in any order; once none is open, move to `planning`."""
        ids = [answer.question_id for answer in answers]
        if len(set(ids)) != len(ids):
            raise AnswerRejectedError("each question may appear only once per call")
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, project_id)
            if status != "discovery":
                raise AnswerRejectedError(
                    f"Project {project_id} is in {status}, not discovery; answers are closed."
                )
            known = {q.question_id for q in (await self._view(project_id, tx)).questions}
            unknown = [str(question_id) for question_id in ids if question_id not in known]
            if unknown:
                raise AnswerRejectedError(f"Project {project_id} has no question {unknown[0]}.")
            for answer in answers:
                await self.store.record_answer(project_id, answer, tx.session)
            questions = (await self._view(project_id, tx)).questions
            if questions and all(question.state != "open" for question in questions):
                await self._apply_transition(
                    tx, project_id, status, "planning", "all questions answered or skipped"
                )
        return await self._view(project_id)

    async def project_view(self, project_id: ProjectId) -> ProjectView:
        return await self._view(project_id)

    async def propose_plan(self, project_id: ProjectId) -> PlanView:
        """Run the planning session, validate its Plan and store it for approval."""
        view = await self._view(project_id)
        if view.status != "planning":
            raise PlanStateError(
                f"Project {project_id} is in {view.status}, not planning; "
                "a Plan cannot be proposed."
            )
        answers = [
            (question.question, question.answer, question.state) for question in view.questions
        ]
        retry_reason: str | None = None
        failures: list[tuple[str, ...]] = []
        for attempt in range(1, max(self.plan_max_attempts, 1) + 1):
            spec = SessionSpec(
                project_id=view.project_id,
                role="master",
                prompt=build_planning_prompt(
                    view.name, view.goal, answers, view.budget_usd, retry_reason
                ),
                system_prompt=PLANNING_SYSTEM_PROMPT,
                output_schema=PLANNING_OUTPUT_SCHEMA,
                model=self.planning_model,
                max_turns=self.planning_max_turns,
                budget_usd=self.planning_budget_usd,
                timeout_s=self.planning_timeout_s,
            )
            session_id: uuid.UUID | None = None
            plan: PlanDraft | None = None
            reasons: tuple[str, ...]
            validation_flags: tuple[str, ...] = ()
            try:
                handle = await self.sessions.start(spec)
                session_id = handle.session_id
                result = await self.sessions.wait(handle.session_id)
            except Exception as error:
                reasons = (f"session error {type(error).__name__}",)
            else:
                if result.status != "completed":
                    reasons = (f"session {result.status}",)
                else:
                    plan, reasons = parse_plan(result.structured_output)
                    if plan is not None:
                        validation = validate_plan(plan, view.budget_usd)
                        reasons = validation.errors
                        validation_flags = validation.flagged_capabilities
                        if reasons:
                            plan = None
            if plan is None:
                failures.append(reasons)
                await self._record_planning_failure(project_id, session_id, attempt, reasons)
                retry_reason = "; ".join(reasons)
                continue
            return await self._store_plan(
                view,
                plan,
                validation_flags,
                session_id,
            )
        last_reasons = failures[-1] if failures else ("no planning attempt ran",)
        raise PlanningFailedError(project_id, last_reasons)

    async def plan_view(self, project_id: ProjectId) -> PlanView:
        plan = await self.store.plan(project_id)
        if plan is None:
            if await self.store.status(project_id) is None:
                raise ProjectNotFoundError(f"No Project {project_id}.")
            raise PlanNotFoundError(f"Project {project_id} has no Plan.")
        return plan

    async def edit_task(
        self, project_id: ProjectId, task_id: uuid.UUID, edit: TaskEdit
    ) -> PlanView:
        view = await self._view(project_id)
        if view.status != "awaiting_plan_approval":
            raise PlanStateError(
                f"Project {project_id} is in {view.status}; Tasks can be edited only "
                "before Plan approval."
            )
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, project_id)
            if status != "awaiting_plan_approval":
                raise PlanStateError(f"Project {project_id} changed to {status}.")
            plan = await self.store.plan(project_id, tx.session, for_update=True)
            if plan is None or plan.status != "proposed":
                raise PlanStateError(f"Project {project_id} has no proposed Plan to edit.")
            draft = draft_from_plan_view(plan)
            new_draft, changed = apply_task_edit(plan, draft, task_id, edit)
            validation = validate_plan(new_draft, view.budget_usd)
            if validation.errors:
                raise PlanEditError("; ".join(validation.errors))
            existing = next((task for task in plan.tasks if task.task_id == task_id), None)
            if existing is None:
                raise TaskNotFoundError(f"No Task {task_id} in the proposed Plan.")
            new_task_draft = next(task for task in new_draft.tasks if task.key == existing.key)
            updated_task = task_view_from_draft(new_task_draft, existing)
            rejected = plan.roster.rejected_by_task if plan.roster is not None else {}
            previous_version = plan.roster.roster_version if plan.roster is not None else 0
            task_ids = {task.key: task.task_id for task in plan.tasks}
            roster = await self._propose_roster(new_draft, task_ids, previous_version + 1, rejected)
            await self.store.save_task(updated_task, tx.session)
            await self.store.save_plan_snapshot(
                plan.plan_id,
                new_draft.summary.strip(),
                new_draft,
                estimated_cost(new_draft),
                validation.flagged_capabilities,
                tx.session,
            )
            if roster is not None:
                await self.store.save_plan_roster(
                    plan.plan_id, roster.model_dump(mode="json"), tx.session
                )
            await tx.record(
                Event(
                    type=TASK_EDITED,
                    actor=ACTOR,
                    project_id=project_id,
                    task_id=task_id,
                    payload={
                        "plan_id": str(plan.plan_id),
                        "task_id": str(task_id),
                        "fields": list(changed),
                        "roster_version": roster.roster_version if roster is not None else None,
                    },
                )
            )
        return await self.plan_view(project_id)

    async def remove_task(self, project_id: ProjectId, task_id: uuid.UUID) -> PlanView:
        view = await self._view(project_id)
        if view.status != "awaiting_plan_approval":
            raise PlanStateError(
                f"Project {project_id} is in {view.status}; Tasks can be removed only "
                "before Plan approval."
            )
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, project_id)
            if status != "awaiting_plan_approval":
                raise PlanStateError(f"Project {project_id} changed to {status}.")
            plan = await self.store.plan(project_id, tx.session, for_update=True)
            if plan is None or plan.status != "proposed":
                raise PlanStateError(f"Project {project_id} has no proposed Plan to edit.")
            existing = next((task for task in plan.tasks if task.task_id == task_id), None)
            if existing is None:
                raise TaskNotFoundError(f"No Task {task_id} in the proposed Plan.")
            dependents = [
                task.key
                for task in plan.tasks
                if task.task_id != task_id and existing.key in task.depends_on
            ]
            if dependents:
                raise PlanEditError(
                    f"Task {existing.key} is depended on by {', '.join(dependents)}; "
                    "edit those Tasks first."
                )
            remaining = tuple(task for task in plan.tasks if task.task_id != task_id)
            if not remaining:
                raise PlanEditError("a Plan must keep at least one Task")
            draft = draft_from_plan_view(plan)
            new_draft = draft.model_copy(
                update={"tasks": tuple(task for task in draft.tasks if task.key != existing.key)}
            )
            validation = validate_plan(new_draft, view.budget_usd)
            if validation.errors:
                raise PlanEditError("; ".join(validation.errors))
            rejected = dict(plan.roster.rejected_by_task) if plan.roster is not None else {}
            rejected.pop(str(task_id), None)
            previous_version = plan.roster.roster_version if plan.roster is not None else 0
            task_ids = {task.key: task.task_id for task in remaining}
            roster = await self._propose_roster(new_draft, task_ids, previous_version + 1, rejected)
            await self.store.delete_task(task_id, tx.session)
            await self.store.save_plan_snapshot(
                plan.plan_id,
                new_draft.summary.strip(),
                new_draft,
                estimated_cost(new_draft),
                validation.flagged_capabilities,
                tx.session,
            )
            if roster is not None:
                await self.store.save_plan_roster(
                    plan.plan_id, roster.model_dump(mode="json"), tx.session
                )
            await tx.record(
                Event(
                    type=TASK_REMOVED,
                    actor=ACTOR,
                    project_id=project_id,
                    task_id=task_id,
                    payload={
                        "plan_id": str(plan.plan_id),
                        "task_id": str(task_id),
                        "key": existing.key,
                        "roster_version": roster.roster_version if roster is not None else None,
                    },
                )
            )
        return await self.plan_view(project_id)

    async def reject_specialist(
        self, project_id: ProjectId, task_id: uuid.UUID, agent_version_id: uuid.UUID
    ) -> PlanView:
        view = await self._view(project_id)
        if view.status != "awaiting_plan_approval":
            raise PlanStateError(
                f"Project {project_id} is in {view.status}; Specialists can be rejected only "
                "before Plan approval."
            )
        if self.roster_manager is None:
            raise PlanStateError("no MultiAgent Manager is connected for recruitment")
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, project_id)
            if status != "awaiting_plan_approval":
                raise PlanStateError(f"Project {project_id} changed to {status}.")
            plan = await self.store.plan(project_id, tx.session, for_update=True)
            if plan is None or plan.status != "proposed":
                raise PlanStateError(f"Project {project_id} has no proposed Plan to edit.")
            task = next((task for task in plan.tasks if task.task_id == task_id), None)
            if task is None:
                raise TaskNotFoundError(f"No Task {task_id} in the proposed Plan.")
            roster = plan.roster
            if roster is None:
                raise PlanEditError("the proposed Plan has no Workforce roster yet")
            current = next((entry for entry in roster.entries if entry.task_id == task_id), None)
            if current is None or current.agent_version_id != agent_version_id:
                raise PlanEditError("that Specialist is not assigned to the Task")
            rejected_map = {key: tuple(value) for key, value in roster.rejected_by_task.items()}
            excluded = tuple(dict.fromkeys((*rejected_map.get(str(task_id), ()), agent_version_id)))
            rejected_map[str(task_id)] = excluded
            proposal = await self.roster_manager.propose_task_roster(
                (
                    TaskRequirement(
                        task_id=task_id,
                        required_capabilities=task.required_capabilities,
                        role=task.role,
                        excluded_agent_version_ids=excluded,
                    ),
                )
            )
            replacement = proposal.entries[0]
            new_entries = tuple(
                roster_entry_view(replacement) if entry.task_id == task_id else entry
                for entry in roster.entries
            )
            new_roster = PlanRosterView(
                roster_version=roster.roster_version + 1,
                entries=new_entries,
                gaps=gaps_from_entries(new_entries),
                rejected_by_task=rejected_map,
            )
            await self.store.save_plan_roster(
                plan.plan_id, new_roster.model_dump(mode="json"), tx.session
            )
            await tx.record(
                Event(
                    type=SPECIALIST_REJECTED,
                    actor=ACTOR,
                    project_id=project_id,
                    task_id=task_id,
                    payload={
                        "plan_id": str(plan.plan_id),
                        "task_id": str(task_id),
                        "rejected_agent_version_id": str(agent_version_id),
                        "replacement_agent_version_id": (
                            str(replacement.agent_version_id)
                            if replacement.agent_version_id is not None
                            else None
                        ),
                        "uncovered_capabilities": list(replacement.uncovered_capabilities),
                        "gaps": list(new_roster.gaps),
                        "roster_version": new_roster.roster_version,
                    },
                )
            )
        return await self.plan_view(project_id)

    async def decide_plan(
        self,
        project_id: ProjectId,
        plan_id: uuid.UUID,
        decision: PlanDecision,
        decision_note: str | None = None,
    ) -> ApprovalRecord | None:
        if decision not in {"approve", "reject"}:
            raise PlanEditError("decision must be approve or reject")
        view = await self._view(project_id)
        if view.status != "awaiting_plan_approval":
            raise PlanStateError(
                f"Project {project_id} is in {view.status}, not awaiting Plan approval."
            )
        plan = await self.store.plan_by_id(plan_id)
        if plan is None or plan.project_id != project_id:
            raise PlanNotFoundError(f"Project {project_id} has no Plan {plan_id}.")
        if plan.status != "proposed":
            raise PlanStateError(f"Plan {plan_id} is {plan.status}, not proposed.")
        if plan.plan_id != (await self.plan_view(project_id)).plan_id:
            raise PlanStateError(f"Plan {plan_id} is not the current proposed Plan.")
        roster = plan.roster
        if decision == "approve":
            if self.roster_manager is not None and roster is None:
                raise PlanStateError("the proposed Plan has no Workforce roster")
            gaps = () if roster is None else roster.gaps
            if gaps:
                raise ApprovalBlockedError(gaps)
            decided_at = utc_now()
            target_status: ProjectStatus = "executing"
            reason = "plan, workforce and budget approved"
        else:
            decided_at = utc_now()
            target_status = "planning"
            reason = "plan rejected by user"
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, project_id)
            if status != "awaiting_plan_approval":
                raise PlanStateError(f"Project {project_id} changed to {status}.")
            current = await self.store.plan(project_id, tx.session, for_update=True)
            if current is None or current.plan_id != plan_id or current.status != "proposed":
                raise PlanStateError(f"Plan {plan_id} changed while deciding.")
            await self.store.decide_plan(
                plan_id,
                "approved" if decision == "approve" else "rejected",
                decision_note,
                decided_at,
                tx.session,
            )
            await tx.record(
                Event(
                    type=PLAN_DECIDED,
                    actor=ACTOR,
                    project_id=project_id,
                    payload={
                        "plan_id": str(plan_id),
                        "version": plan.version,
                        "decision": "approved" if decision == "approve" else "rejected",
                        "roster_version": roster.roster_version if roster is not None else None,
                    },
                )
            )
            await self._apply_transition(
                tx,
                project_id,
                "awaiting_plan_approval",
                target_status,
                reason,
            )
        if decision == "reject":
            return None
        approved_plan = await self.store.plan(project_id)
        if approved_plan is None:
            raise PlanNotFoundError(f"Project {project_id} has no Plan.")
        # The approval is committed; a failure here escalates and tick() retries the step.
        await self._provision(project_id, approved_plan, view)
        return await self.approval_record(project_id)

    async def approval_record(self, project_id: ProjectId) -> ApprovalRecord | None:
        plan = await self.store.plan(project_id)
        if plan is None or plan.status != "approved":
            return None
        roster = plan.roster or PlanRosterView()
        if plan.decided_at is None:
            raise PlanStateError(f"Approved Plan {plan.plan_id} has no decision time.")
        view = await self._view(project_id)
        return ApprovalRecord(
            project_id=project_id,
            plan_id=plan.plan_id,
            plan_version=plan.version,
            roster_version=roster.roster_version,
            budget_usd=view.budget_usd,
            budget_estimate_usd=plan.budget_estimate_usd,
            approved_at=plan.decided_at,
            roster=roster,
            decision_note=plan.decision_note,
        )

    async def tick(self, project_id: ProjectId) -> TickResult:
        """One deterministic scheduling step: promote, dispatch, evaluate and integrate.

        Only one tick runs per Project at a time; a second caller returns at once.
        """
        async with self.store.tick_lock(project_id) as acquired:
            if not acquired:
                return TickResult(
                    project_id=project_id,
                    project_status=(await self._view(project_id)).status,
                    reason=ANOTHER_TICK,
                )
            return await self._tick(project_id)

    async def _tick(self, project_id: ProjectId) -> TickResult:
        view = await self._view(project_id)
        if view.status != "executing":
            return TickResult(
                project_id=project_id,
                project_status=view.status,
                reason="project is not executing",
            )
        if view.spent_usd >= view.budget_usd:
            await self._escalate(project_id, "project budget reached")
            return TickResult(
                project_id=project_id,
                project_status="paused",
                escalated=True,
                reason="project budget reached",
            )
        if self.roster_manager is None or self.execution_repo is None or self.feedback is None:
            return TickResult(
                project_id=project_id,
                project_status=view.status,
                reason="execution collaborators are not configured",
            )
        plan = await self.store.plan(project_id)
        if plan is None or plan.status != "approved":
            return TickResult(
                project_id=project_id,
                project_status=view.status,
                reason="the Plan is not approved",
            )
        try:
            await self._provision(project_id, plan, view)
        except ProvisioningFailedError as error:
            return TickResult(
                project_id=project_id,
                project_status=view.status,
                escalated=True,
                reason=f"provisioning failed: {error.step}",
            )
        tasks = list(plan.tasks)
        now = utc_now()
        # Promote pending Tasks whose dependencies are all done.
        by_key = {task.key: task for task in tasks}
        async with self.bus.transaction() as tx:
            updated_tasks: list[TaskView] = []
            for task in tasks:
                if task.status == "pending" and dependencies_done(task, by_key):
                    promoted = await self._task_state_event(
                        tx,
                        project_id,
                        task,
                        "ready",
                        "dependencies done" if task.depends_on else "no dependencies",
                        ready_at=now,
                    )
                    updated_tasks.append(promoted)
                else:
                    updated_tasks.append(task)
        tasks = updated_tasks
        tasks_by_id = {task.task_id: task for task in tasks}
        running = [task for task in tasks if task.status == "running"]
        candidates = ready_tasks(tasks, running)
        dispatched: list[uuid.UUID] = []
        completed: list[uuid.UUID] = []
        retried: list[uuid.UUID] = []
        blocked: list[uuid.UUID] = []
        escalated = False
        for candidate in candidates:
            try:
                task = tasks_by_id[candidate.task_id]
                if task.status != "ready":
                    continue
                view = await self._view(project_id)
                if view.spent_usd >= view.budget_usd:
                    await self._escalate(project_id, "project budget reached")
                    escalated = True
                    break
                assignment = await self.roster_manager.assign(task.task_id)
                if assignment.decision in {"queue", "reduce"}:
                    break
                if assignment.decision == "reject":
                    async with self.bus.transaction() as tx:
                        rejected = await self._task_state_event(
                            tx,
                            project_id,
                            task,
                            "blocked",
                            assignment.reason,
                            blocked_reason=assignment.reason,
                        )
                    tasks_by_id[task.task_id] = rejected
                    blocked.append(task.task_id)
                    continue
                if assignment.agent_instance_id is None:
                    async with self.bus.transaction() as tx:
                        rejected = await self._task_state_event(
                            tx,
                            project_id,
                            task,
                            "blocked",
                            "assignment launched without a Specialist",
                            blocked_reason="no_specialist",
                        )
                    tasks_by_id[task.task_id] = rejected
                    blocked.append(task.task_id)
                    continue
                instance_id = assignment.agent_instance_id
                if task.workspace_id is not None:
                    workspace_id = task.workspace_id
                else:
                    try:
                        workspace = await self.execution_repo.create_workspace(
                            project_id, task.task_id, list(task.write_paths)
                        )
                    except Exception as error:
                        reason_text = f"could not create Worktree: {type(error).__name__}"
                        blocked_reason = (
                            "merge_conflict" if task.conflict_count > 0 else "workspace_unavailable"
                        )
                        async with self.bus.transaction() as tx:
                            failed_workspace = await self._task_state_event(
                                tx,
                                project_id,
                                task,
                                "blocked",
                                reason_text,
                                blocked_reason=blocked_reason,
                            )
                        tasks_by_id[task.task_id] = failed_workspace
                        blocked.append(task.task_id)
                        await self.roster_manager.release(instance_id)
                        await self._record_escalation(project_id, reason_text)
                        escalated = True
                        continue
                    workspace_id = workspace.id
                try:
                    worker = await self.roster_manager.worker_spec(instance_id, task.task_id)
                    session = await self.sessions.start(
                        SessionSpec(
                            project_id=project_id,
                            task_id=task.task_id,
                            agent_instance_id=instance_id,
                            role="worker",
                            prompt=build_worker_prompt(task, task.review_findings),
                            system_prompt=worker.system_prompt,
                            model=worker.model,
                            max_turns=self.worker_max_turns,
                            budget_usd=self._worker_budget(task, view),
                            timeout_s=self.worker_timeout_s,
                            workspace_id=workspace_id,
                        )
                    )
                except Exception:
                    await self.roster_manager.release(instance_id)
                    raise
                check_task_transition(task.status, "running")
                running_task = task.model_copy(
                    update={
                        "status": "running",
                        "attempt": task.attempt + 1,
                        "started_at": utc_now(),
                        "agent_instance_id": instance_id,
                        "workspace_id": workspace_id,
                        "session_id": session.session_id,
                        "blocked_reason": None,
                    }
                )
                async with self.bus.transaction() as tx:
                    # Save the Task before recording events: its session_id foreign key waits on
                    # the Session row, which the Session Manager may still be updating.
                    await self.store.save_task(running_task, tx.session, expected_status="ready")
                    await tx.record(
                        Event(
                            type=TASK_STATE_CHANGED,
                            actor=ACTOR,
                            project_id=project_id,
                            task_id=task.task_id,
                            payload={
                                "task_id": str(task.task_id),
                                "from": task.status,
                                "to": "running",
                                "reason": "dispatched to Specialist",
                            },
                        )
                    )
                    await tx.record(
                        Event(
                            type=TASK_DISPATCHED,
                            actor=ACTOR,
                            project_id=project_id,
                            task_id=task.task_id,
                            agent_instance_id=instance_id,
                            session_id=session.session_id,
                            payload={
                                "task_id": str(task.task_id),
                                "session_id": str(session.session_id),
                                "agent_instance_id": str(instance_id),
                            },
                        )
                    )
                tasks_by_id[task.task_id] = running_task
                dispatched.append(task.task_id)
                result = await self.sessions.wait(session.session_id)
                new_spent = await self.store.add_spent(project_id, result.cost_usd)
                current = await self.store.task(task.task_id)
                if (
                    current is None
                    or current.status != "running"
                    or current.session_id != session.session_id
                ):
                    # Someone else settled this attempt while it ran (on_event, on a Session
                    # failure): leave their decision and its Specialist release in place.
                    if current is not None:
                        tasks_by_id[task.task_id] = current
                    if new_spent >= view.budget_usd:
                        await self._escalate(project_id, "project budget reached")
                        escalated = True
                        break
                    continue
                if result.status != "completed":
                    reason = result.failure_reason or result.status
                    async with self.bus.transaction() as tx:
                        failed = await self._task_state_event(
                            tx,
                            project_id,
                            running_task,
                            "blocked",
                            f"session {result.status}",
                            blocked_reason=reason,
                            session_id=None,
                        )
                    tasks_by_id[task.task_id] = failed
                    blocked.append(task.task_id)
                    await self.roster_manager.release(instance_id)
                    if result.status == "budget_exhausted":
                        await self._record_escalation(project_id, "session budget exhausted")
                    if new_spent >= view.budget_usd:
                        await self._escalate(project_id, "project budget reached")
                        escalated = True
                        break
                    continue
                commit = await self.execution_repo.snapshot(
                    workspace_id, f"Task {task.key} attempt {running_task.attempt}"
                )
                if commit is None:
                    async with self.bus.transaction() as tx:
                        empty = await self._task_state_event(
                            tx,
                            project_id,
                            running_task,
                            "blocked",
                            "session completed without changes",
                            blocked_reason="no_changes",
                            session_id=None,
                        )
                    tasks_by_id[task.task_id] = empty
                    blocked.append(task.task_id)
                    await self.roster_manager.release(instance_id)
                    continue
                async with self.bus.transaction() as tx:
                    in_review = await self._task_state_event(
                        tx,
                        project_id,
                        running_task,
                        "in_review",
                        "session completed and snapshot committed",
                        session_id=None,
                    )
                tasks_by_id[task.task_id] = in_review
                evaluation = await self.feedback.evaluate(
                    EvaluationRequest(
                        project_id=project_id,
                        task_id=task.task_id,
                        workspace_id=workspace_id,
                        agent_version_id=worker.agent_version_id,
                        evaluated_commit=commit,
                        acceptance_criteria=task.acceptance_criteria,
                        checks=(),
                        attempt=in_review.attempt,
                    )
                )
                if evaluation.verdict == "pass":
                    integration = await self.execution_repo.integrate(workspace_id)
                    if integration.status == "integrated":
                        async with self.bus.transaction() as tx:
                            done = await self._task_state_event(
                                tx,
                                project_id,
                                in_review,
                                "done",
                                "verdict pass and integrated",
                                completed_at=utc_now(),
                                blocked_reason=None,
                                review_findings=(),
                            )
                        tasks_by_id[task.task_id] = done
                        completed.append(task.task_id)
                        await self.roster_manager.release(instance_id)
                        await self.execution_repo.remove_workspace(workspace_id)
                    elif integration.status == "conflicted":
                        outcome = await self._handle_conflict(project_id, in_review, integration)
                        tasks_by_id[task.task_id] = outcome
                        if outcome.status == "blocked":
                            blocked.append(task.task_id)
                        else:
                            retried.append(task.task_id)
                        await self.roster_manager.release(instance_id)
                    else:
                        async with self.bus.transaction() as tx:
                            failed_integration = await self._task_state_event(
                                tx,
                                project_id,
                                in_review,
                                "blocked",
                                f"integration ended {integration.status}",
                                blocked_reason="integration_failed",
                            )
                        tasks_by_id[task.task_id] = failed_integration
                        blocked.append(task.task_id)
                        await self.roster_manager.release(instance_id)
                elif evaluation.verdict == "needs_changes":
                    if in_review.review_cycles < in_review.max_review_cycles:
                        async with self.bus.transaction() as tx:
                            needs = await self._task_state_event(
                                tx,
                                project_id,
                                in_review,
                                "needs_changes",
                                "evaluation requested changes",
                                review_cycles=in_review.review_cycles + 1,
                                review_findings=_finding_lines(evaluation.findings),
                            )
                            ready = await self._task_state_event(
                                tx,
                                project_id,
                                needs,
                                "ready",
                                "re-dispatch after changes",
                                ready_at=utc_now(),
                            )
                        tasks_by_id[task.task_id] = ready
                        retried.append(task.task_id)
                        await self.roster_manager.release(instance_id)
                    else:
                        async with self.bus.transaction() as tx:
                            limited = await self._task_state_event(
                                tx,
                                project_id,
                                in_review,
                                "blocked",
                                "review cycle limit reached",
                                blocked_reason="max_review_cycles",
                            )
                        tasks_by_id[task.task_id] = limited
                        blocked.append(task.task_id)
                        await self.roster_manager.release(instance_id)
                        await self._record_escalation(project_id, "review cycle limit reached")
                else:
                    reason = (
                        "evaluation_failed" if evaluation.verdict == "fail" else "evaluation_error"
                    )
                    async with self.bus.transaction() as tx:
                        stopped = await self._task_state_event(
                            tx,
                            project_id,
                            in_review,
                            "blocked",
                            f"evaluation verdict {evaluation.verdict}",
                            blocked_reason=reason,
                        )
                    tasks_by_id[task.task_id] = stopped
                    blocked.append(task.task_id)
                    await self.roster_manager.release(instance_id)
                if new_spent >= view.budget_usd:
                    await self._escalate(project_id, "project budget reached")
                    escalated = True
                    break
            except TaskChangedError:
                # Another caller (on_event) moved the Task mid-attempt; its decision stands.
                current = await self.store.task(candidate.task_id)
                if current is not None:
                    tasks_by_id[candidate.task_id] = current
                continue
        refreshed = await self.store.plan(project_id)
        view_after = await self._view(project_id)
        if (
            not escalated
            and view_after.status == "executing"
            and refreshed is not None
            and refreshed.tasks
            and all(task.status == "done" for task in refreshed.tasks)
        ):
            async with self.bus.transaction() as tx:
                status = await self._locked_status(tx, project_id)
                if status == "executing":
                    await self._apply_transition(
                        tx, project_id, "executing", "reviewing", "every task done"
                    )
            view_after = await self._view(project_id)
        return TickResult(
            project_id=project_id,
            project_status=view_after.status,
            dispatched=tuple(dispatched),
            completed=tuple(completed),
            retried=tuple(retried),
            blocked=tuple(blocked),
            escalated=escalated,
        )

    async def on_event(self, event: Event) -> None:
        """React to another Pillar's failure event when a Task is still running."""
        if event.project_id is None or event.task_id is None:
            return
        if event.type not in {
            "session.failed",
            "session.timed_out",
            "session.interrupted",
            "session.budget_exhausted",
        }:
            return
        task = await self.store.task(event.task_id)
        if task is None or task.status != "running" or task.session_id != event.session_id:
            return
        raw_reason = event.payload.get("reason")
        reason = raw_reason if isinstance(raw_reason, str) and raw_reason else event.type
        try:
            async with self.bus.transaction() as tx:
                status = await self._locked_status(tx, event.project_id)
                if status is None:
                    return
                await self._task_state_event(
                    tx,
                    event.project_id,
                    task,
                    "blocked",
                    f"session event {event.type}",
                    blocked_reason=reason,
                    session_id=None,
                )
        except TaskChangedError:
            return  # tick() already settled this attempt.
        if task.agent_instance_id is not None and self.roster_manager is not None:
            await self.roster_manager.release(task.agent_instance_id)

    async def _task_state_event(
        self,
        tx: _EventTransactionPort,
        project_id: uuid.UUID,
        task: TaskView,
        target: TaskStatus,
        reason: str,
        **updates: object,
    ) -> TaskView:
        """Move the Task, if its stored status is still `task.status`, and record the event.

        Raises TaskChangedError, with nothing written, when another caller moved it first.
        """
        check_task_transition(task.status, target)
        updated = task.model_copy(update={"status": target, **updates})
        await self.store.save_task(updated, tx.session, expected_status=task.status)
        await tx.record(
            Event(
                type=TASK_STATE_CHANGED,
                actor=ACTOR,
                project_id=project_id,
                task_id=task.task_id,
                payload={
                    "task_id": str(task.task_id),
                    "from": task.status,
                    "to": target,
                    "reason": reason,
                },
            )
        )
        return updated

    async def _handle_conflict(
        self, project_id: ProjectId, task: TaskView, integration: IntegrationResult
    ) -> TaskView:
        conflicts = ", ".join(integration.conflicts)
        if task.conflict_count >= 1:
            async with self.bus.transaction() as tx:
                blocked = await self._task_state_event(
                    tx,
                    project_id,
                    task,
                    "blocked",
                    f"second merge conflict: {conflicts}",
                    blocked_reason="merge_conflict",
                    conflict_count=task.conflict_count + 1,
                )
            await self._record_escalation(project_id, "second merge conflict")
            return blocked
        async with self.bus.transaction() as tx:
            needs = await self._task_state_event(
                tx,
                project_id,
                task,
                "needs_changes",
                f"merge conflict on {conflicts}",
                conflict_count=task.conflict_count + 1,
                review_findings=(
                    f"merge conflict on {conflicts}: the integration branch changed these files "
                    "since your attempt; redo the change on the current integration branch",
                ),
            )
            ready = await self._task_state_event(
                tx,
                project_id,
                needs,
                "ready",
                "re-dispatch after merge conflict",
                ready_at=utc_now(),
                workspace_id=None,
            )
        return ready

    async def _escalate(self, project_id: ProjectId, reason: str) -> None:
        approval_id = new_id()
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, project_id)
            if status == "executing":
                await self._apply_transition(tx, project_id, "executing", "paused", reason)
            await tx.record(
                Event(
                    type=PROJECT_ESCALATED,
                    actor=ACTOR,
                    project_id=project_id,
                    payload={"approval_id": str(approval_id), "reason": reason},
                )
            )

    async def _record_escalation(self, project_id: ProjectId, reason: str) -> None:
        approval_id = new_id()
        async with self.bus.transaction() as tx:
            await tx.record(
                Event(
                    type=PROJECT_ESCALATED,
                    actor=ACTOR,
                    project_id=project_id,
                    payload={"approval_id": str(approval_id), "reason": reason},
                )
            )

    async def _provision(self, project_id: ProjectId, plan: PlanView, view: ProjectView) -> None:
        """Run each post-approval step that has not finished yet, once, and stamp it.

        Recruiting and preparing are not idempotent in their Pillars, so the stamp on the
        Plan is what makes a retry safe. A failure records an escalation and raises.
        """
        if (
            plan.workforce_recruited_at is None
            and self.roster_manager is not None
            and plan.roster is not None
        ):
            approved_roster = ApprovedTaskRoster(
                entries=tuple(
                    TaskRosterEntry(
                        task_id=entry.task_id,
                        agent_version_id=entry.agent_version_id,
                        role=entry.role,
                        capabilities=entry.capabilities,
                        uncovered_capabilities=entry.uncovered_capabilities,
                        permissions=entry.permissions,
                    )
                    for entry in plan.roster.entries
                ),
                project_max_concurrency=view.max_concurrency or 3,
            )
            try:
                await self.roster_manager.recruit_task_roster(project_id, approved_roster)
            except Exception as error:
                await self._provisioning_failed(project_id, "recruiting the Workforce", error)
            await self.store.mark_provisioned(plan.plan_id, "workforce", utc_now())
        if plan.repository_prepared_at is None and self.repo_preparer is not None:
            try:
                await self.repo_preparer.prepare(
                    project_id, Path(view.repo_path), view.base_branch, view.slug
                )
            except Exception as error:
                await self._provisioning_failed(project_id, "preparing the repository", error)
            await self.store.mark_provisioned(plan.plan_id, "repository", utc_now())

    async def _provisioning_failed(
        self, project_id: ProjectId, step: str, error: Exception
    ) -> NoReturn:
        reason = f"{step} failed: {type(error).__name__}"
        await self._record_escalation(project_id, reason)
        raise ProvisioningFailedError(project_id, step, type(error).__name__) from error

    def _worker_budget(self, task: TaskView, view: ProjectView) -> Decimal:
        """The Task's estimate (or the default), never more than the Project has left."""
        wanted = task.estimated_cost_usd if task.estimated_cost_usd > 0 else self.worker_budget_usd
        return min(wanted, view.budget_usd - view.spent_usd)

    async def _propose_roster(
        self,
        draft: PlanDraft,
        task_ids: dict[str, uuid.UUID],
        roster_version: int,
        rejected_by_task: dict[str, tuple[uuid.UUID, ...]],
    ) -> PlanRosterView | None:
        if self.roster_manager is None:
            return None
        requirements = tuple(
            TaskRequirement(
                task_id=task_ids[task.key.strip()],
                required_capabilities=task_capabilities(task),
                role=task.role.strip(),
                excluded_agent_version_ids=rejected_by_task.get(
                    str(task_ids[task.key.strip()]), ()
                ),
            )
            for task in draft.tasks
        )
        proposal = await self.roster_manager.propose_task_roster(requirements)
        roster = roster_view_from_proposal(
            proposal, roster_version=roster_version, rejected_by_task=rejected_by_task
        )
        return roster

    async def _record_planning_failure(
        self,
        project_id: uuid.UUID,
        session_id: uuid.UUID | None,
        attempt: int,
        reasons: tuple[str, ...],
    ) -> None:
        async with self.bus.transaction() as tx:
            await tx.record(
                Event(
                    type=PLAN_VALIDATION_FAILED,
                    actor=ACTOR,
                    project_id=project_id,
                    session_id=session_id,
                    payload={
                        "attempt": attempt,
                        "reasons": list(reasons),
                    },
                )
            )

    async def _store_plan(
        self,
        view: ProjectView,
        plan_draft: PlanDraft,
        flagged_capabilities: tuple[str, ...],
        session_id: uuid.UUID | None,
    ) -> PlanView:
        plan_id = new_id()
        task_ids = {task.key.strip(): new_id() for task in plan_draft.tasks}
        roster = await self._propose_roster(plan_draft, task_ids, 1, {})
        milestones = tuple(
            NewMilestone(
                milestone_id=new_id(),
                ordinal=ordinal,
                title=milestone.title.strip(),
                description=milestone.description,
            )
            for ordinal, milestone in enumerate(plan_draft.milestones, 1)
        )
        tasks = tuple(
            NewTask(
                task_id=task_ids[task.key.strip()],
                key=task.key.strip(),
                title=task.title.strip(),
                description=task.description,
                role=task.role.strip(),
                required_capabilities=task_capabilities(task),
                acceptance_criteria=tuple(
                    criterion.strip() for criterion in task.acceptance_criteria
                ),
                depends_on=tuple(task.depends_on),
                write_paths=tuple(task.write_paths),
                suggested_workflow=task.suggested_workflow,
                reviewer_capability=task.reviewer_capability.strip(),
                priority=task.priority,
                estimated_cost_usd=task.estimated_cost_usd,
                resources=dict(task.resources),
            )
            for task in plan_draft.tasks
        )
        estimate = sum((task.estimated_cost_usd for task in plan_draft.tasks), Decimal("0"))
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, view.project_id)
            if status != "planning":
                raise PlanStateError(
                    f"Project {view.project_id} changed to {status} while planning ran."
                )
            previous = await self.store.plan(view.project_id, tx.session, for_update=True)
            version = 1 if previous is None else previous.version + 1
            new_plan = NewPlan(
                plan_id=plan_id,
                project_id=view.project_id,
                version=version,
                summary=plan_draft.summary.strip(),
                plan=plan_draft,
                budget_estimate_usd=estimate,
                flagged_capabilities=flagged_capabilities,
                created_by_session_id=session_id,
                milestones=milestones,
                tasks=tasks,
            )
            await self.store.save_plan(new_plan, tx.session)
            if roster is not None:
                await self.store.save_plan_roster(
                    plan_id, roster.model_dump(mode="json"), tx.session
                )
            await tx.record(
                Event(
                    type=PLAN_PROPOSED,
                    actor=ACTOR,
                    project_id=view.project_id,
                    session_id=session_id,
                    payload={
                        "plan_id": str(plan_id),
                        "version": version,
                        "decision": "proposed",
                        "flagged_capabilities": list(flagged_capabilities),
                    },
                )
            )
            await self._apply_transition(
                tx,
                view.project_id,
                "planning",
                "awaiting_plan_approval",
                "plan validated and proposed",
            )
        stored = await self.store.plan(view.project_id)
        if stored is None:
            raise PlanNotFoundError(f"Project {view.project_id} has no Plan.")
        return stored

    async def _view(
        self, project_id: uuid.UUID, tx: _EventTransactionPort | None = None
    ) -> ProjectView:
        view = await self.store.view(project_id, None if tx is None else tx.session)
        if view is None:
            raise ProjectNotFoundError(f"No Project {project_id}.")
        return view

    async def _locked_status(
        self, tx: _EventTransactionPort, project_id: uuid.UUID
    ) -> ProjectStatus:
        status = await self.store.status(project_id, tx.session, for_update=True)
        if status is None:
            raise ProjectNotFoundError(f"No Project {project_id}.")
        return status

    async def _leave_draft(self, project_id: uuid.UUID, repo_path: str, base_branch: str) -> None:
        """`draft → discovery` once `RepoManager.inspect` reports a clean repository.

        `inspect` itself rejects a path that is not a repository's top level and a missing
        base branch; only uncommitted changes are left to check here.
        """
        try:
            inspection = await self.repo.inspect(Path(repo_path), base_branch)
        except Exception as error:
            raise RepositoryNotReadyError(
                project_id, f"repository inspection failed: {type(error).__name__}"
            ) from error
        problem = _repository_problem(inspection)
        if problem is not None:
            raise RepositoryNotReadyError(project_id, problem)
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, project_id)
            await self._apply_transition(
                tx, project_id, status, "discovery", "repository inspected and clean"
            )

    async def _apply_transition(
        self,
        tx: _EventTransactionPort,
        project_id: uuid.UUID,
        current: ProjectStatus,
        target: ProjectStatus,
        reason: str,
    ) -> None:
        """Change the status inside `tx`, the caller's transaction, with its event."""
        check_transition(current, target)
        await self.store.set_status(project_id, target, tx.session)
        await tx.record(_state_event(project_id, current, target, reason))

    async def _discover(self, project_id: uuid.UUID) -> None:
        questions, session_id = await self._ask(await self._view(project_id))
        new = [
            NewQuestion(new_id(), ordinal, item.question, item.rationale)
            for ordinal, item in enumerate(questions, 1)
        ]
        async with self.bus.transaction() as tx:
            status = await self._locked_status(tx, project_id)
            if status != "discovery" or (await self._view(project_id, tx)).questions:
                raise DiscoveryStateError(
                    f"Project {project_id} changed while discovery ran (status {status})."
                )
            await self.store.add_questions(project_id, new, tx.session)
            await tx.record(
                Event(
                    type=QUESTIONS_POSTED,
                    actor=ACTOR,
                    project_id=project_id,
                    session_id=session_id,
                    payload={"question_ids": [str(question.question_id) for question in new]},
                )
            )
            if not new:
                await self._apply_transition(
                    tx, project_id, "discovery", "planning", "no clarifying questions needed"
                )

    async def _ask(self, view: ProjectView) -> tuple[tuple[ParsedQuestion, ...], uuid.UUID]:
        """Run the discovery session, retrying once; the last failure is raised, chained."""
        reason: str | None = None
        cause: Exception | None = None
        for _ in range(_DISCOVERY_ATTEMPTS):
            spec = SessionSpec(
                project_id=view.project_id,
                role="master",
                prompt=build_discovery_prompt(view.name, view.goal, reason),
                system_prompt=DISCOVERY_SYSTEM_PROMPT,
                output_schema=DISCOVERY_OUTPUT_SCHEMA,
                model=self.discovery_model,
                max_turns=self.discovery_max_turns,
                budget_usd=self.discovery_budget_usd,
                timeout_s=self.discovery_timeout_s,
            )
            try:
                handle = await self.sessions.start(spec)
                result = await self.sessions.wait(handle.session_id)
            except Exception as error:
                # Only the class name goes into the prompt; the error itself stays chained.
                reason, cause = f"session error {type(error).__name__}", error
                continue
            cause = None
            if result.status != "completed":
                reason = f"session {result.status}"
                continue
            questions = parse_questions(result.structured_output)
            if questions is None:
                reason = "the answer did not match the questions schema"
                continue
            return questions, handle.session_id
        raise DiscoveryFailedError(view.project_id, reason or "no attempt ran") from cause
