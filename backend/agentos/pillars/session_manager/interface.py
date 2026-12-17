"""Public Session Manager types and protocols."""

import uuid
from decimal import Decimal
from typing import Literal, Protocol

from pydantic import BaseModel, Field, JsonValue

from agentos.infrastructure.runtime import RuntimeFeature

SessionRole = Literal["master", "feedback_review", "feedback_check", "worker"]
SessionStatus = Literal[
    "starting",
    "active",
    "interrupted",
    "completed",
    "failed",
    "timed_out",
    "budget_exhausted",
    "abandoned",
]
CheckpointReason = Literal["pre_compact", "progress", "interval", "suspend", "completion", "manual"]
type CheckpointId = uuid.UUID


class SessionSpec(BaseModel, frozen=True):
    project_id: uuid.UUID
    task_id: uuid.UUID | None = None
    agent_instance_id: uuid.UUID | None = None
    role: SessionRole = "master"
    prompt: str
    system_prompt: str = ""
    output_schema: dict[str, JsonValue] | None = None
    required_features: frozenset[RuntimeFeature] = frozenset()
    model: str = Field(min_length=1)
    max_turns: int = Field(gt=0)
    budget_usd: Decimal = Field(gt=0)
    timeout_s: float = Field(gt=0)
    workspace_id: uuid.UUID | None = None


class SessionHandle(BaseModel, frozen=True):
    session_id: uuid.UUID
    status: Literal["starting"] = "starting"


class SessionResult(BaseModel, frozen=True):
    status: Literal["completed", "failed", "timed_out", "budget_exhausted", "interrupted"]
    structured_output: dict[str, JsonValue] | None = None
    final_text: str | None = None
    cost_usd: Decimal = Field(ge=0)
    turns: int = Field(ge=0)
    checkpoint_id: uuid.UUID | None = None
    failure_reason: str | None = None
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cache_read_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)
    runtime_session_ref: str | None = None
    provider: str | None = None
    runtime: str | None = None


class SessionView(BaseModel, frozen=True):
    session_id: uuid.UUID
    status: SessionStatus
    role: SessionRole
    cost_usd: Decimal
    turns: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    provider: str
    runtime: str
    runtime_session_ref: str | None = None


class RecoveryOutcome(BaseModel, frozen=True):
    session_id: uuid.UUID
    status: Literal["interrupted"] = "interrupted"


class WorkspaceSnapshotter(Protocol):
    async def snapshot(self, workspace_id: uuid.UUID, message: str) -> str | None: ...


class SessionManager(Protocol):
    async def start(self, spec: SessionSpec) -> SessionHandle: ...
    async def wait(self, session_id: uuid.UUID) -> SessionResult: ...
    async def interrupt(self, session_id: uuid.UUID, reason: str) -> None: ...
    async def checkpoint(self, session_id: uuid.UUID, reason: CheckpointReason) -> CheckpointId: ...
    async def suspend(self, session_id: uuid.UUID, reason: str) -> CheckpointId: ...
    async def recover_interrupted(self) -> list[RecoveryOutcome]: ...
    async def session_view(self, session_id: uuid.UUID) -> SessionView: ...
