"""The one interface through which AgentOS talks to an AI model."""

from collections.abc import AsyncIterator
from typing import Protocol

from agentos.infrastructure.runtime.model import (
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
)


class AgentRuntime(Protocol):
    """Runs one request and streams its events, ending with exactly one `RuntimeResult`.

    To interrupt a run, cancel the task that consumes the stream. `provider_id` and
    `runtime_id` name the Model provider it reaches and the Agent runtime it is (ADR 0014).
    `capabilities` declares the features and environments it can enforce (ADR 0014).
    """

    @property
    def provider_id(self) -> str: ...

    @property
    def runtime_id(self) -> str: ...

    @property
    def capabilities(self) -> RuntimeCapabilities: ...

    def run(self, request: RuntimeRequest) -> AsyncIterator[RuntimeEvent]: ...
