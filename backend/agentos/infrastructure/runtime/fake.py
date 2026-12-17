"""A scripted, deterministic AgentRuntime for tests: no network, SDK or database."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from agentos.infrastructure.runtime.model import RuntimeEvent, RuntimeRequest, RuntimeResult


@dataclass(frozen=True)
class Hang:
    """A script step that never finishes: the run waits until its consumer is cancelled."""


@dataclass(frozen=True)
class Raise:
    """A script step that raises `error` in the consumer, like a runtime failing mid-run."""

    error: Exception


type ScriptStep = RuntimeEvent | Hang | Raise
_FINAL_STEPS = (RuntimeResult, Hang, Raise)


class FakeRuntime:
    """Replays a fixed script for every run.

    A script ends the way a real run can end: with exactly one `RuntimeResult`, with
    `Raise(error)` for a runtime that fails, or with `Hang()` for a run that never finishes.
    `requests` records every request; `hanging` is set once a run reaches `Hang()`, so a test
    can interrupt it at a known point; `cancelled` turns true once a consumer stops a run.
    Its provider and runtime ids are `fake` unless a test names the runtime it stands in for.
    """

    def __init__(
        self,
        script: Sequence[ScriptStep],
        *,
        provider_id: str = "fake",
        runtime_id: str = "fake",
    ) -> None:
        steps = tuple(script)
        if not steps or not isinstance(steps[-1], _FINAL_STEPS):
            raise ValueError("a FakeRuntime script must end with a RuntimeResult, Raise or Hang")
        if any(isinstance(step, _FINAL_STEPS) for step in steps[:-1]):
            raise ValueError("a FakeRuntime script may hold only one final step, at the end")
        self._script = steps
        self.provider_id = provider_id
        self.runtime_id = runtime_id
        self.requests: list[RuntimeRequest] = []
        self.hanging = asyncio.Event()
        self.cancelled = False

    async def run(self, request: RuntimeRequest) -> AsyncIterator[RuntimeEvent]:
        # Like a real runtime, refuse a request addressed to another runtime or provider.
        if request.runtime != self.runtime_id:
            raise ValueError(f"request is for runtime {request.runtime!r}, not {self.runtime_id}")
        if request.provider != self.provider_id:
            raise ValueError(
                f"request is for provider {request.provider!r}, not {self.provider_id}"
            )
        self.requests.append(request)
        try:
            for step in self._script:
                if isinstance(step, Hang):
                    self.hanging.set()
                    await asyncio.get_running_loop().create_future()
                elif isinstance(step, Raise):
                    raise step.error
                else:
                    yield step
        except asyncio.CancelledError:
            self.cancelled = True
            raise
