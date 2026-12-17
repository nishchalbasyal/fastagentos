"""What a Session sends to an AI model and what streams back (AgentOS types only, no SDK types)."""

from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue, field_validator

type RuntimeStatus = Literal["completed", "failed", "budget_exhausted", "max_turns"]
"""How a model run ended. `budget_exhausted` is "Cost limit reached" in product text."""

type RuntimeFeature = Literal[
    "structured_output",
    "built_in_tools",
    "mcp",
    "per_tool_permissions",
    "hard_budget",
    "resume",
]
"""A static capability an Agent runtime may support (ADR 0014)."""

type RuntimeEnvironment = Literal["host", "container"]
"""Where an Agent runtime may run a Session (ADR 0014)."""


class RuntimeCapabilities(BaseModel, frozen=True):
    """What an Agent runtime can enforce, published statically (ADR 0014).

    Unsupported means refused, never silently degraded: the Session Manager checks these
    before it calls `run`.
    """

    providers: frozenset[str] = Field(min_length=1)
    structured_output: bool
    built_in_tools: bool
    mcp: bool
    per_tool_permissions: bool
    hard_budget: bool
    resume: bool
    environments: frozenset[RuntimeEnvironment] = Field(min_length=1)

    @field_validator("providers")
    @classmethod
    def _validate_providers(cls, providers: frozenset[str]) -> frozenset[str]:
        if any(not provider or provider != provider.strip() for provider in providers):
            raise ValueError("provider names must be non-blank and have no surrounding whitespace")
        return providers

    def supports(self, feature: RuntimeFeature) -> bool:
        return bool(getattr(self, feature))

    def runs_in(self, environment: RuntimeEnvironment) -> bool:
        return environment in self.environments


class RuntimeRequest(BaseModel, frozen=True):
    """One model run: the prompt, its limits and the folders it may use (ADR 0014).

    `provider` and `runtime` name the Model provider and Agent runtime that must run it.
    `state_dir` is the runtime's private folder inside `cwd`; `resume_ref` is the opaque
    reference a runtime returned as `runtime_session_ref`, for resuming (M2.10).
    `max_budget_usd` is the Session's Cost limit, stored as `sessions.budget_usd`.
    """

    prompt: str
    system_prompt: str
    model: str = Field(min_length=1)
    output_schema: dict[str, JsonValue] | None = None
    max_turns: int = Field(gt=0)
    max_budget_usd: Decimal = Field(gt=0)
    provider: str = Field(min_length=1)
    runtime: str = Field(min_length=1)
    state_dir: Path
    cwd: Path
    resume_ref: str | None = None


class TextDelta(BaseModel, frozen=True):
    """A piece of the model's text, in the order it arrived."""

    kind: Literal["text_delta"] = "text_delta"
    text: str


class UsageUpdate(BaseModel, frozen=True):
    """Spending so far in this run. Every value is cumulative, not an increment."""

    kind: Literal["usage"] = "usage"
    cost_usd: Decimal = Field(ge=0)
    turns: int = Field(ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cache_read_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)


class RuntimeResult(BaseModel, frozen=True):
    """The one final event of a run, with cumulative cost, turns and token counts.

    `cost_usd` is what the run spent, stored as `sessions.spent_usd`. `runtime_session_ref`
    is the runtime's own opaque id for the run (for the Claude Agent SDK, its session id).
    `error_kind` is an exception class name or a fixed code, never an error message.
    """

    kind: Literal["result"] = "result"
    status: RuntimeStatus
    final_text: str | None = None
    structured_output: dict[str, JsonValue] | None = None
    cost_usd: Decimal = Field(default=Decimal(0), ge=0)
    turns: int = Field(default=0, ge=0)
    runtime_session_ref: str | None = None
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cache_read_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)
    error_kind: str | None = None


type RuntimeEvent = Annotated[TextDelta | UsageUpdate | RuntimeResult, Field(discriminator="kind")]
"""What a run streams: text pieces and usage updates, then exactly one `RuntimeResult`."""
