"""A scripted, deterministic CheckRunner: runs no command."""

import uuid
from collections import deque
from collections.abc import Mapping, Sequence

from agentos.infrastructure.checks.model import CheckRun, CheckSpec

type CheckStep = CheckRun | Exception


class FakeCheckRunner:
    """Returns each check's scripted runs in order; an `Exception` step is raised.

    `calls` records `(method, check name, failed_tests)` for every call. A call past the end of
    a check's script fails with `AssertionError`, so a test sees an unexpected extra run.
    """

    def __init__(self, script: Mapping[str, Sequence[CheckStep]]) -> None:
        self._script = {name: deque(steps) for name, steps in script.items()}
        self.calls: list[tuple[str, str, tuple[str, ...]]] = []

    async def run(self, workspace_id: uuid.UUID, check: CheckSpec) -> CheckRun:
        self.calls.append(("run", check.name, ()))
        return self._next(check.name)

    async def rerun_failed(
        self, workspace_id: uuid.UUID, check: CheckSpec, failed_tests: tuple[str, ...]
    ) -> CheckRun:
        self.calls.append(("rerun_failed", check.name, failed_tests))
        return self._next(check.name)

    def _next(self, name: str) -> CheckRun:
        steps = self._script.get(name)
        if not steps:
            raise AssertionError(f"FakeCheckRunner has no scripted run left for check {name!r}")
        step = steps.popleft()
        if isinstance(step, Exception):
            raise step
        return step
