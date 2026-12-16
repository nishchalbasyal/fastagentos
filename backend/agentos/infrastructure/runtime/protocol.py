"""The one interface through which AgentOS talks to an AI model."""

from collections.abc import AsyncIterator
from typing import Protocol

from agentos.infrastructure.runtime.model import RuntimeEvent, RuntimeRequest


class AgentRuntime(Protocol):
    """Runs one request and streams its events, ending with exactly one `RuntimeResult`.

    To interrupt a run, cancel the task that consumes the stream.
    """

    def run(self, request: RuntimeRequest) -> AsyncIterator[RuntimeEvent]: ...
