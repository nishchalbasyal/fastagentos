"""Test-local fakes for the Master Agent's collaborators."""

import asyncio
import uuid
from collections import deque
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pydantic import JsonValue

from agentos.infrastructure.events.model import Event
from agentos.pillars.master_agent.interface import (
    DiscoveryAnswer,
    DiscoveryQuestionView,
    PlanDraft,
    PlanRosterView,
    PlanStatus,
    PlanView,
    ProjectStatus,
    ProjectView,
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
from agentos.pillars.repo_manager.interface import RepoInspection
from agentos.pillars.session_manager.interface import SessionHandle, SessionResult, SessionSpec


def questions_result(*questions: str, **overrides: object) -> SessionResult:
    values: dict[str, object] = {
        "status": "completed",
        "cost_usd": Decimal("0.01"),
        "turns": 1,
        "structured_output": {
            "questions": [{"question": text, "rationale": f"why: {text}"} for text in questions]
        },
    }
    values.update(overrides)
    return SessionResult.model_validate(values)


class FakeRepo:
    """`inspect` returns a clean repository unless `dirty` or `error` says otherwise."""

    def __init__(
        self, dirty: dict[str, list[str]] | None = None, error: Exception | None = None
    ) -> None:
        self.dirty = dirty or {"staged": [], "unstaged": [], "untracked": []}
        self.error = error
        self.calls: list[tuple[Path, str]] = []

    async def inspect(self, repo_path: Path, base_branch: str) -> RepoInspection:
        self.calls.append((repo_path, base_branch))
        if self.error is not None:
            raise self.error
        return RepoInspection(
            path=repo_path,
            base_branch=base_branch,
            base_commit="a" * 40,
            dirty=self.dirty,
            object_format="sha1",
            git_version="2.47.0",
        )


class FakeSessions:
    """Each `start` takes the next scripted step: a SessionResult for `wait`, or an exception."""

    def __init__(self, script: Sequence[SessionResult | Exception]) -> None:
        self._script = deque(script)
        self.specs: list[SessionSpec] = []
        self._results: dict[uuid.UUID, SessionResult] = {}

    async def start(self, spec: SessionSpec) -> SessionHandle:
        self.specs.append(spec)
        if not self._script:
            raise AssertionError("FakeSessions has no scripted discovery left")
        step = self._script.popleft()
        if isinstance(step, Exception):
            raise step
        handle = SessionHandle(session_id=uuid.uuid4())
        self._results[handle.session_id] = step
        return handle

    async def wait(self, session_id: uuid.UUID) -> SessionResult:
        return self._results[session_id]


@dataclass
class _Project:
    record: ProjectRecord
    status: ProjectStatus = "draft"
    questions: list[DiscoveryQuestionView] = field(default_factory=list)


class FakeStore:
    """An in-memory ProjectStore; it ignores the session argument."""

    def __init__(self) -> None:
        self.projects: dict[uuid.UUID, _Project] = {}
        self.plans: dict[uuid.UUID, PlanView] = {}
        self.spent: dict[uuid.UUID, Decimal] = {}
        self._tick_locks: dict[uuid.UUID, asyncio.Lock] = {}

    async def create(self, record: ProjectRecord, session: object | None = None) -> None:
        self.projects[record.project_id] = _Project(record)

    async def status(
        self, project_id: uuid.UUID, session: object | None = None, *, for_update: bool = False
    ) -> ProjectStatus | None:
        project = self.projects.get(project_id)
        return None if project is None else project.status

    async def set_status(
        self, project_id: uuid.UUID, status: ProjectStatus, session: object | None = None
    ) -> None:
        self.projects[project_id].status = status

    async def add_questions(
        self, project_id: uuid.UUID, questions: Sequence[NewQuestion], session: object | None = None
    ) -> None:
        for question in questions:
            self.projects[project_id].questions.append(
                DiscoveryQuestionView(
                    question_id=question.question_id,
                    ordinal=question.ordinal,
                    question=question.question,
                    rationale=question.rationale,
                    state="open",
                    answer=None,
                    answered_at=None,
                    skipped_at=None,
                )
            )

    async def record_answer(
        self, project_id: uuid.UUID, answer: DiscoveryAnswer, session: object | None = None
    ) -> bool:
        questions = self.projects[project_id].questions
        for index, question in enumerate(questions):
            if question.question_id == answer.question_id:
                now = datetime.now(UTC)
                questions[index] = (
                    question.model_copy(
                        update={
                            "state": "skipped",
                            "answer": None,
                            "answered_at": None,
                            "skipped_at": now,
                        }
                    )
                    if answer.skip
                    else question.model_copy(
                        update={
                            "state": "answered",
                            "answer": answer.answer,
                            "answered_at": now,
                            "skipped_at": None,
                        }
                    )
                )
                return True
        return False

    async def view(
        self, project_id: uuid.UUID, session: object | None = None
    ) -> ProjectView | None:
        project = self.projects.get(project_id)
        if project is None:
            return None
        record = project.record
        return ProjectView(
            project_id=record.project_id,
            name=record.name,
            slug=record.slug,
            goal=record.goal,
            repo_path=record.repo_path,
            base_branch=record.base_branch,
            status=project.status,
            budget_usd=record.budget_usd,
            spent_usd=self.spent.get(project_id, Decimal(0)),
            questions=tuple(sorted(project.questions, key=lambda view: view.ordinal)),
        )

    async def save_plan(self, plan: NewPlan, session: object | None = None) -> None:
        self.plans[plan.plan_id] = PlanView(
            plan_id=plan.plan_id,
            project_id=plan.project_id,
            version=plan.version,
            status="proposed",
            summary=plan.summary,
            milestones=(),
            tasks=tuple(
                TaskView(
                    task_id=task.task_id,
                    key=task.key,
                    title=task.title,
                    description=task.description,
                    role=task.role,
                    required_capabilities=task.required_capabilities,
                    acceptance_criteria=task.acceptance_criteria,
                    depends_on=task.depends_on,
                    write_paths=task.write_paths,
                    suggested_workflow=task.suggested_workflow,
                    reviewer_capability=task.reviewer_capability,
                    priority=task.priority,
                    estimated_cost_usd=task.estimated_cost_usd,
                    resources=task.resources,
                    max_review_cycles=task.max_review_cycles,
                )
                for task in plan.tasks
            ),
            budget_estimate_usd=plan.budget_estimate_usd,
            flagged_capabilities=plan.flagged_capabilities,
            created_by_session_id=plan.created_by_session_id,
        )

    async def plan(
        self,
        project_id: uuid.UUID,
        session: object | None = None,
        *,
        for_update: bool = False,
    ) -> PlanView | None:
        matching = [p for p in self.plans.values() if p.project_id == project_id]
        return max(matching, key=lambda p: p.version, default=None)

    async def plan_by_id(
        self, plan_id: uuid.UUID, session: object | None = None
    ) -> PlanView | None:
        return self.plans.get(plan_id)

    async def save_plan_snapshot(
        self,
        plan_id: uuid.UUID,
        summary: str,
        plan: PlanDraft,
        budget_estimate_usd: Decimal,
        flagged_capabilities: tuple[str, ...],
        session: object | None = None,
    ) -> None:
        current = self.plans[plan_id]
        self.plans[plan_id] = current.model_copy(
            update={
                "summary": summary,
                "budget_estimate_usd": budget_estimate_usd,
                "flagged_capabilities": flagged_capabilities,
            }
        )

    async def save_plan_roster(
        self,
        plan_id: uuid.UUID,
        roster: dict[str, JsonValue] | None,
        session: object | None = None,
    ) -> None:
        current = self.plans[plan_id]
        parsed = None if roster is None else PlanRosterView.model_validate(roster)
        self.plans[plan_id] = current.model_copy(update={"roster": parsed})

    async def decide_plan(
        self,
        plan_id: uuid.UUID,
        status: PlanStatus,
        decision_note: str | None,
        decided_at: datetime | None,
        session: object | None = None,
    ) -> None:
        current = self.plans[plan_id]
        self.plans[plan_id] = current.model_copy(
            update={"status": status, "decision_note": decision_note, "decided_at": decided_at}
        )

    async def task(self, task_id: uuid.UUID, session: object | None = None) -> TaskView | None:
        for plan in self.plans.values():
            for task in plan.tasks:
                if task.task_id == task_id:
                    return task
        return None

    async def save_task(
        self,
        task: TaskView,
        session: object | None = None,
        *,
        expected_status: TaskStatus | None = None,
    ) -> None:
        for plan_id, plan in list(self.plans.items()):
            stored = next((item for item in plan.tasks if item.task_id == task.task_id), None)
            if stored is not None:
                if expected_status is not None and stored.status != expected_status:
                    raise TaskChangedError(task.task_id, expected_status, stored.status)
                self.plans[plan_id] = plan.model_copy(
                    update={
                        "tasks": tuple(
                            task if item.task_id == task.task_id else item for item in plan.tasks
                        )
                    }
                )
                return
        raise LookupError(f"No Task {task.task_id}.")

    async def mark_provisioned(
        self,
        plan_id: uuid.UUID,
        step: ProvisioningStep,
        at: datetime,
        session: object | None = None,
    ) -> None:
        field_name = "workforce_recruited_at" if step == "workforce" else "repository_prepared_at"
        self.plans[plan_id] = self.plans[plan_id].model_copy(update={field_name: at})

    @asynccontextmanager
    async def tick_lock(self, project_id: uuid.UUID) -> AsyncIterator[bool]:
        lock = self._tick_locks.setdefault(project_id, asyncio.Lock())
        if lock.locked():
            yield False
            return
        async with lock:
            yield True

    async def delete_task(self, task_id: uuid.UUID, session: object | None = None) -> None:
        for plan_id, plan in list(self.plans.items()):
            if any(item.task_id == task_id for item in plan.tasks):
                self.plans[plan_id] = plan.model_copy(
                    update={"tasks": tuple(t for t in plan.tasks if t.task_id != task_id)}
                )
                return

    async def add_spent(
        self, project_id: uuid.UUID, amount: Decimal, session: object | None = None
    ) -> Decimal:
        total = self.spent.get(project_id, Decimal(0)) + amount
        self.spent[project_id] = total
        return total


class FakeTransaction:
    def __init__(self, bus: "FakeBus") -> None:
        self._bus = bus
        self._pending: list[Event] = []
        self.session = None

    async def record(self, event: Event) -> object:
        if self._bus.fail_on == event.type:
            raise RuntimeError("event store unavailable")
        self._pending.append(event)
        return event


class FakeBus:
    """Keeps an event only when its transaction block finishes without an exception."""

    def __init__(self, fail_on: str | None = None) -> None:
        self.events: list[Event] = []
        self.fail_on = fail_on

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[FakeTransaction]:
        transaction = FakeTransaction(self)
        yield transaction
        self.events.extend(transaction._pending)

    def types(self) -> list[str]:
        return [event.type for event in self.events]
