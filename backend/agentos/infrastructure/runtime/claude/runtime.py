"""The Claude Agent SDK implementation of AgentRuntime."""

from collections.abc import AsyncIterator, Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKError, ResultError, query

from agentos.infrastructure.runtime.model import (
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
    RuntimeResult,
    TextDelta,
    UsageUpdate,
)


class ClaudeRuntime:
    """Runs host Sessions in isolated, per-session Claude folders."""

    provider_id = "anthropic"
    runtime_id = "claude-agent-sdk"
    # Host Sessions run tool-less with MCP off, enforce max_budget_usd, and refuse
    # resume until M2.10.
    capabilities = RuntimeCapabilities(
        providers=frozenset({"anthropic"}),
        structured_output=True,
        built_in_tools=False,
        mcp=False,
        per_tool_permissions=False,
        hard_budget=True,
        resume=False,
        environments=frozenset({"host"}),
    )

    def __init__(self, root: Path) -> None:
        self._sessions_root = root.resolve() / "sessions"

    async def run(self, request: RuntimeRequest) -> AsyncIterator[RuntimeEvent]:
        if request.runtime != self.runtime_id:
            raise ValueError(f"request is for runtime {request.runtime!r}, not {self.runtime_id}")
        if request.provider != self.provider_id:
            raise ValueError(
                f"request is for provider {request.provider!r}, not {self.provider_id}"
            )
        if request.resume_ref is not None:
            raise ValueError("SDK session resume is not supported until M2.10")
        if self._sessions_root.is_symlink():
            raise ValueError("sessions root must not be a symlink")
        self._sessions_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self._sessions_root.is_dir():
            raise ValueError("sessions root must be a directory")
        self._sessions_root.chmod(0o700)

        cwd = request.cwd.resolve()
        state_dir = request.state_dir.resolve()
        if cwd.parent != self._sessions_root or cwd.name in {"", ".", ".."}:
            raise ValueError("request cwd must be one direct child of the sessions root")
        if state_dir != cwd / self.runtime_id:
            raise ValueError("request state_dir must be the cwd's folder named by the runtime id")
        if request.cwd.is_symlink() or request.state_dir.is_symlink():
            raise ValueError("session directories must not be symlinks")

        if cwd.exists() and not cwd.is_dir():
            raise ValueError("request cwd must be a directory")
        cwd.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(path.is_file() or path.is_symlink() for path in cwd.rglob("*")):
            raise ValueError("request cwd must not contain existing files")
        cwd.chmod(0o700)
        state_dir.mkdir(mode=0o700, exist_ok=True)
        if state_dir.is_symlink() or not state_dir.is_dir():
            raise ValueError("request state_dir must be a directory")
        state_dir.chmod(0o700)

        options = ClaudeAgentOptions(
            tools=[],
            setting_sources=[],
            mcp_servers={},
            strict_mcp_config=True,
            env={
                "CLAUDE_CONFIG_DIR": str(state_dir),
                "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            },
            cwd=cwd,
            system_prompt=request.system_prompt,
            model=request.model,
            max_turns=request.max_turns,
            max_budget_usd=float(request.max_budget_usd),
            output_format=(
                {"type": "json_schema", "schema": request.output_schema}
                if request.output_schema is not None
                else None
            ),
        )

        result_message: object | None = None
        try:
            async for message in query(prompt=request.prompt, options=options):
                if _is_result_message(message):
                    result_message = message
                    usage = _usage_fields(getattr(message, "usage", None))
                    cost = _cost(getattr(message, "total_cost_usd", None))
                    turns = _count(getattr(message, "num_turns", 0))
                    yield UsageUpdate(
                        cost_usd=cost,
                        turns=turns,
                        input_tokens=usage["input_tokens"],
                        output_tokens=usage["output_tokens"],
                        cache_read_tokens=usage["cache_read_tokens"],
                        cache_write_tokens=usage["cache_write_tokens"],
                    )
                    continue

                content = getattr(message, "content", ())
                if isinstance(content, (list, tuple)):
                    for block in content:
                        text = getattr(block, "text", None)
                        if isinstance(text, str):
                            yield TextDelta(text=text)

        except ResultError as error:
            if result_message is not None:
                usage = _usage_fields(getattr(result_message, "usage", None))
                yield _result(
                    result_message,
                    usage,
                    _cost(getattr(result_message, "total_cost_usd", None)),
                    _count(getattr(result_message, "num_turns", 0)),
                    error_kind=type(error).__name__,
                )
                return
            usage = _usage_fields(error.data.get("usage"))
            cost = _cost(error.data.get("total_cost_usd"))
            turns = _count(error.data.get("num_turns", 0))
            yield UsageUpdate(
                cost_usd=cost,
                turns=turns,
                **usage,
            )
            yield _result(error, usage, cost, turns)
            return
        except ClaudeSDKError as error:
            if result_message is not None:
                usage = _usage_fields(getattr(result_message, "usage", None))
                yield _result(
                    result_message,
                    usage,
                    _cost(getattr(result_message, "total_cost_usd", None)),
                    _count(getattr(result_message, "num_turns", 0)),
                    error_kind=type(error).__name__,
                )
                return
            yield RuntimeResult(status="failed", error_kind=type(error).__name__)
            return

        if result_message is not None:
            usage = _usage_fields(getattr(result_message, "usage", None))
            yield _result(
                result_message,
                usage,
                _cost(getattr(result_message, "total_cost_usd", None)),
                _count(getattr(result_message, "num_turns", 0)),
            )
            return
        yield RuntimeResult(status="failed", error_kind="MissingResultMessage")


def _is_result_message(message: object) -> bool:
    return all(
        hasattr(message, field)
        for field in ("subtype", "is_error", "num_turns", "total_cost_usd", "usage")
    )


def _usage_fields(raw_usage: object) -> dict[str, int]:
    usage: Mapping[str, Any] = raw_usage if isinstance(raw_usage, Mapping) else {}
    return {
        "input_tokens": _count(usage.get("input_tokens", 0)),
        "output_tokens": _count(usage.get("output_tokens", 0)),
        "cache_read_tokens": _count(usage.get("cache_read_input_tokens", 0)),
        "cache_write_tokens": _count(usage.get("cache_creation_input_tokens", 0)),
    }


def _count(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    raise ValueError("SDK returned an invalid usage count")


def _cost(value: object) -> Decimal:
    if value is None:
        return Decimal(0)
    try:
        cost = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("SDK returned an invalid cost") from error
    if not cost.is_finite() or cost < 0:
        raise ValueError("SDK returned an invalid cost")
    return cost


def _result(
    message: object,
    usage: dict[str, int],
    cost: Decimal,
    turns: int,
    *,
    error_kind: str | None = None,
) -> RuntimeResult:
    subtype = getattr(message, "subtype", None)
    is_error = getattr(message, "is_error", False)
    if subtype == "error_max_budget_usd":
        status = "budget_exhausted"
        error_kind = None
    elif subtype == "error_max_turns":
        status = "max_turns"
        error_kind = None
    elif error_kind is not None:
        status = "failed"
    elif subtype == "success" and not is_error:
        status = "completed"
        error_kind = None
    else:
        status = "failed"
        error_kind = error_kind or ResultError.__name__

    final_text = getattr(message, "result", None) if status == "completed" else None
    structured_output = getattr(message, "structured_output", None)
    if status != "completed" or not isinstance(structured_output, dict):
        structured_output = None

    session_id = getattr(message, "session_id", None)
    if not isinstance(session_id, str):
        session_id = None
    return RuntimeResult(
        status=status,
        final_text=final_text if isinstance(final_text, str) else None,
        structured_output=structured_output,
        cost_usd=cost,
        turns=turns,
        runtime_session_ref=session_id,
        input_tokens=usage["input_tokens"],
        output_tokens=usage["output_tokens"],
        cache_read_tokens=usage["cache_read_tokens"],
        cache_write_tokens=usage["cache_write_tokens"],
        error_kind=error_kind,
    )
