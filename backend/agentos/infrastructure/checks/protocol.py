"""The CheckRunner interface: fake until M2.7, then a check container."""

import uuid
from typing import Protocol

from agentos.infrastructure.checks.model import CheckRun, CheckSpec


class CheckRunner(Protocol):
    async def run(self, workspace_id: uuid.UUID, check: CheckSpec) -> CheckRun: ...

    async def rerun_failed(
        self, workspace_id: uuid.UUID, check: CheckSpec, failed_tests: tuple[str, ...]
    ) -> CheckRun: ...
