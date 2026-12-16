"""Check specifications and results exchanged with a check runner."""

from typing import Literal

from pydantic import BaseModel, Field

CheckRunStatus = Literal["passed", "failed", "crashed"]


class CheckSpec(BaseModel, frozen=True):
    """One deterministic check: a command run in a Workspace."""

    name: str = Field(min_length=1)
    command: str = Field(min_length=1)
    required: bool = True


class CheckRun(BaseModel, frozen=True):
    """One run of a check. `crashed` means the runner broke (crash or timeout), not the code."""

    status: CheckRunStatus
    exit_code: int | None
    duration_ms: int = Field(ge=0)
    summary: str
    failed_tests: tuple[str, ...] = ()
