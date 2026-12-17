"""Test-local fakes for the Master Agent's collaborators."""

import uuid
from collections import deque
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from agentos.infrastructure.events.model import Event
from agentos.pillars.master_agent.interface import (
    DiscoveryAnswer,
    DiscoveryQuestionView,
    ProjectStatus,
    ProjectView,
)
from agentos.pillars.master_agent.store import NewQuestion, ProjectRecord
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
class _Question:
    view: DiscoveryQuestionView


@dataclass
class _Project:
    record: ProjectRecord
    status: ProjectStatus = "draft"
    questions: list[_Question] = field(default_factory=list)


class FakeStore:
    """An in-memory ProjectStore; it ignores the session argument."""

    def __init__(self) -> None:
        self.projects: dict[uuid.UUID, _Project] = {}

    async def create(self, record: ProjectRecord, session: object | None) -> None:
        self.projects[record.project_id] = _Project(record)

    async def status(
        self, project_id: uuid.UUID, session: object | None, *, for_update: bool = False
    ) -> ProjectStatus | None:
        project = self.projects.get(project_id)
        return None if project is None else project.status

    async def set_status(
        self, project_id: uuid.UUID, status: ProjectStatus, session: object | None
    ) -> None:
        self.projects[project_id].status = status

    async def add_questions(
        self, project_id: uuid.UUID, questions: Sequence[NewQuestion], session: object | None
    ) -> None:
        for question in questions:
            self.projects[project_id].questions.append(
                _Question(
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
            )

    async def record_answer(
        self, project_id: uuid.UUID, answer: DiscoveryAnswer, session: object | None
    ) -> bool:
        for question in self.projects[project_id].questions:
            if question.view.question_id == answer.question_id:
                now = datetime.now(UTC)
                question.view = (
                    question.view.model_copy(
                        update={
                            "state": "skipped",
                            "answer": None,
                            "answered_at": None,
                            "skipped_at": now,
                        }
                    )
                    if answer.skip
                    else question.view.model_copy(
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
            questions=tuple(
                sorted((q.view for q in project.questions), key=lambda view: view.ordinal)
            ),
        )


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
