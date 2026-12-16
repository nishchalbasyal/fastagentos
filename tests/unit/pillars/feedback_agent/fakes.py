"""Test-local fakes for the Feedback Agent's collaborators."""

import uuid
from collections import deque
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from decimal import Decimal

from agentos.infrastructure.events.model import Event
from agentos.pillars.feedback_agent.interface import EvaluationView, HumanFeedbackInput
from agentos.pillars.feedback_agent.store import EvaluationRecord
from agentos.pillars.repo_manager.interface import DiffSummary, ScopeReport
from agentos.pillars.session_manager.interface import SessionHandle, SessionResult, SessionSpec


def review_result(**overrides: object) -> SessionResult:
    values: dict[str, object] = {"status": "completed", "cost_usd": Decimal("0.01"), "turns": 1}
    values.update(overrides)
    return SessionResult.model_validate(values)


class FakeRepo:
    def __init__(
        self,
        violations: Sequence[str] = (),
        paths: Sequence[str] = ("app.py",),
        diff: bytes = b"diff --git a/app.py b/app.py\n+++ b/app.py\n+print('hi')\n",
        error: Exception | None = None,
    ) -> None:
        self.violations = tuple(violations)
        self.paths = tuple(paths)
        self.diff_bytes = diff
        self.error = error
        self.calls: list[str] = []

    async def verify_scope(self, workspace_id: uuid.UUID) -> ScopeReport:
        self.calls.append("verify_scope")
        if self.error is not None:
            raise self.error
        return ScopeReport(workspace_id=workspace_id, violations=self.violations)

    async def diff(self, workspace_id: uuid.UUID) -> DiffSummary:
        self.calls.append("diff")
        return DiffSummary(workspace_id=workspace_id, paths=self.paths, diff=self.diff_bytes)


class FakeSessions:
    """Each `start` takes the next scripted step: a SessionResult for `wait`, or an exception."""

    def __init__(self, script: Sequence[SessionResult | Exception]) -> None:
        self._script = deque(script)
        self.specs: list[SessionSpec] = []
        self._results: dict[uuid.UUID, SessionResult] = {}

    async def start(self, spec: SessionSpec) -> SessionHandle:
        self.specs.append(spec)
        if not self._script:
            raise AssertionError("FakeSessions has no scripted review left")
        step = self._script.popleft()
        if isinstance(step, Exception):
            raise step
        handle = SessionHandle(session_id=uuid.uuid4())
        self._results[handle.session_id] = step
        return handle

    async def wait(self, session_id: uuid.UUID) -> SessionResult:
        return self._results[session_id]


class FakeStore:
    def __init__(self) -> None:
        self.records: dict[uuid.UUID, EvaluationRecord] = {}
        self.feedback: list[HumanFeedbackInput] = []

    async def find(
        self, task_id: uuid.UUID, attempt: int, session: object | None = None
    ) -> EvaluationView | None:
        for record in self.records.values():
            if record.task_id == task_id and record.attempt == attempt:
                return record.view()
        return None

    async def save(self, record: EvaluationRecord, session: object | None = None) -> None:
        self.records[record.evaluation_id] = record

    async def view(self, evaluation_id: uuid.UUID) -> EvaluationView | None:
        record = self.records.get(evaluation_id)
        return None if record is None else record.view()

    async def save_human_feedback(
        self, feedback_id: uuid.UUID, fb: HumanFeedbackInput, session: object | None = None
    ) -> None:
        self.feedback.append(fb)


class FakeTransaction:
    def __init__(self, bus: "FakeBus") -> None:
        self._bus = bus
        self.session = None

    async def record(self, event: Event) -> object:
        if self._bus.fail_on == event.type:
            raise RuntimeError("event store unavailable")
        self._bus.events.append(event)
        return event


class FakeBus:
    def __init__(self, fail_on: str | None = None) -> None:
        self.events: list[Event] = []
        self.fail_on = fail_on

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[FakeTransaction]:
        yield FakeTransaction(self)
