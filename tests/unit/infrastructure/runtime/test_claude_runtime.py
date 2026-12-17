from __future__ import annotations

import stat
from collections.abc import AsyncIterator, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Protocol

import pytest

from agentos.infrastructure.runtime import (
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
    RuntimeResult,
    TextDelta,
    UsageUpdate,
)
from agentos.infrastructure.runtime.claude import ClaudeRuntime
from agentos.infrastructure.runtime.claude import runtime as claude_runtime


class FakeProviderError(Exception):
    pass


class _Options(Protocol):
    @property
    def tools(self) -> object: ...

    @property
    def setting_sources(self) -> Sequence[str] | None: ...

    @property
    def mcp_servers(self) -> object: ...

    @property
    def strict_mcp_config(self) -> bool: ...

    @property
    def env(self) -> Mapping[str, str]: ...

    @property
    def cwd(self) -> Path | str | None: ...

    @property
    def model(self) -> str | None: ...

    @property
    def max_turns(self) -> int | None: ...

    @property
    def max_budget_usd(self) -> float | None: ...

    @property
    def output_format(self) -> Mapping[str, Any] | None: ...


def _request(root: Path, session_id: str = "session-a") -> RuntimeRequest:
    cwd = root / "sessions" / session_id
    return RuntimeRequest(
        prompt="Plan the project.",
        system_prompt="You are the Master Agent.",
        model="claude-haiku-5-5",
        output_schema={"type": "object", "properties": {"steps": {"type": "array"}}},
        max_turns=3,
        max_budget_usd=Decimal("0.10"),
        provider="anthropic",
        runtime="claude-agent-sdk",
        state_dir=cwd / "claude-agent-sdk",
        cwd=cwd,
    )


def _assistant(text: str) -> SimpleNamespace:
    return SimpleNamespace(content=[SimpleNamespace(text=text)])


def _result(
    *,
    subtype: str = "success",
    is_error: bool = False,
    text: str = '{"steps":["a"]}',
) -> SimpleNamespace:
    return SimpleNamespace(
        subtype=subtype,
        is_error=is_error,
        result=text,
        structured_output={"steps": ["a"]},
        total_cost_usd=0.012,
        num_turns=2,
        session_id="sdk-session-a",
        usage={
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_read_input_tokens": 5,
            "cache_creation_input_tokens": 3,
        },
    )


def _mock_query(
    monkeypatch: pytest.MonkeyPatch,
    messages: list[object] | None = None,
    error: Exception | None = None,
) -> list[_Options]:
    calls: list[_Options] = []

    async def query(*, prompt: str, options: _Options) -> AsyncIterator[object]:
        calls.append(options)
        for message in messages or []:
            yield message
        if error is not None:
            raise error

    monkeypatch.setattr(claude_runtime, "query", query)
    return calls


async def _collect(runtime: ClaudeRuntime, request: RuntimeRequest) -> list[RuntimeEvent]:
    return [event async for event in runtime.run(request)]


async def test_claude_runtime_maps_sdk_stream_and_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sessions_root = tmp_path / "sessions"
    calls = _mock_query(monkeypatch, [_assistant("Plan"), _result()])

    events = await _collect(ClaudeRuntime(sessions_root), _request(sessions_root))

    assert [type(event) for event in events] == [TextDelta, UsageUpdate, RuntimeResult]
    assert events[0] == TextDelta(text="Plan")
    assert events[1] == UsageUpdate(
        cost_usd=Decimal("0.012"),
        turns=2,
        input_tokens=100,
        output_tokens=20,
        cache_read_tokens=5,
        cache_write_tokens=3,
    )
    assert events[2] == RuntimeResult(
        status="completed",
        final_text='{"steps":["a"]}',
        structured_output={"steps": ["a"]},
        cost_usd=Decimal("0.012"),
        turns=2,
        runtime_session_ref="sdk-session-a",
        input_tokens=100,
        output_tokens=20,
        cache_read_tokens=5,
        cache_write_tokens=3,
    )
    assert len(calls) == 1


async def test_host_options_disable_tools_and_setting_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = _request(tmp_path)
    calls = _mock_query(monkeypatch, [_result()])

    await _collect(ClaudeRuntime(tmp_path), request)

    options = calls[0]
    assert options.tools == []
    assert options.setting_sources == []
    assert options.mcp_servers == {}
    assert options.strict_mcp_config is True
    assert options.env["CLAUDE_CONFIG_DIR"] == str(request.state_dir)
    assert options.env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert options.cwd == request.cwd
    assert options.cwd != Path.cwd()
    assert request.cwd.is_dir()
    assert list(request.cwd.iterdir()) == [request.state_dir]
    assert stat.S_IMODE(request.cwd.stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / "sessions").stat().st_mode) == 0o700


async def test_host_options_apply_request_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = _request(tmp_path)
    calls = _mock_query(monkeypatch, [_result()])

    await _collect(ClaudeRuntime(tmp_path), request)

    options = calls[0]
    assert options.model == request.model
    assert options.max_turns == request.max_turns
    assert Decimal(str(options.max_budget_usd)) == request.max_budget_usd
    assert options.output_format == {
        "type": "json_schema",
        "schema": request.output_schema,
    }


async def test_sessions_get_distinct_config_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _mock_query(monkeypatch, [_result(), _result()])
    runtime = ClaudeRuntime(tmp_path)

    await _collect(runtime, _request(tmp_path, "session-a"))
    await _collect(runtime, _request(tmp_path, "session-b"))

    first, second = calls
    first_config_dir = Path(first.env["CLAUDE_CONFIG_DIR"])
    second_config_dir = Path(second.env["CLAUDE_CONFIG_DIR"])
    assert first_config_dir != second_config_dir
    assert first.cwd != second.cwd
    assert first_config_dir == tmp_path / "sessions" / "session-a" / "claude-agent-sdk"
    assert second_config_dir == tmp_path / "sessions" / "session-b" / "claude-agent-sdk"


@pytest.mark.parametrize(
    ("messages", "error", "expected_status", "expected_error_kind"),
    [
        (
            [_result(subtype="error_max_budget_usd", is_error=True)],
            None,
            "budget_exhausted",
            None,
        ),
        (
            [_result(subtype="error_max_turns", is_error=True)],
            None,
            "max_turns",
            None,
        ),
        (
            None,
            FakeProviderError("provider unavailable"),
            "failed",
            "FakeProviderError",
        ),
    ],
)
async def test_sdk_outcomes_are_explicit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    messages: list[object] | None,
    error: Exception | None,
    expected_status: str,
    expected_error_kind: str | None,
) -> None:
    if isinstance(error, FakeProviderError):
        monkeypatch.setattr(claude_runtime, "ClaudeSDKError", FakeProviderError)
    _mock_query(monkeypatch, messages=messages, error=error)

    result = (await _collect(ClaudeRuntime(tmp_path), _request(tmp_path)))[-1]

    assert isinstance(result, RuntimeResult)
    assert result.status == expected_status
    assert result.status != "completed"
    assert result.error_kind == expected_error_kind


async def test_sdk_exception_and_logs_do_not_expose_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sentinel = "sentinel-test-token-not-a-real-credential"
    monkeypatch.setenv("ANTHROPIC_API_KEY", sentinel)
    monkeypatch.setattr(claude_runtime, "ClaudeSDKError", FakeProviderError)
    _mock_query(monkeypatch, error=FakeProviderError(f"request failed with {sentinel}"))

    events = await _collect(ClaudeRuntime(tmp_path), _request(tmp_path))

    assert isinstance(events[-1], RuntimeResult)
    assert events[-1].status == "failed"
    assert events[-1].error_kind == "FakeProviderError"
    assert sentinel not in repr(events)
    assert sentinel not in caplog.text


async def test_runtime_rejects_request_outside_its_sessions_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _mock_query(monkeypatch, [_result()])
    request = _request(tmp_path / "other-root")

    with pytest.raises(ValueError):
        await _collect(ClaudeRuntime(tmp_path), request)

    assert calls == []


async def test_runtime_accepts_session_manager_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _mock_query(monkeypatch, [_result()])
    runtime = ClaudeRuntime(tmp_path)

    await _collect(runtime, _request(tmp_path, "s1"))

    misplaced_request = RuntimeRequest(
        prompt="Plan the project.",
        system_prompt="You are the Master Agent.",
        model="claude-haiku-5-5",
        output_schema={"type": "object"},
        max_turns=3,
        max_budget_usd=Decimal("0.10"),
        provider="anthropic",
        runtime="claude-agent-sdk",
        state_dir=tmp_path / "s1" / "claude-agent-sdk",
        cwd=tmp_path / "s1",
    )
    with pytest.raises(ValueError):
        await _collect(runtime, misplaced_request)

    assert len(calls) == 1


async def test_runtime_refuses_existing_session_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _mock_query(monkeypatch, [_result()])
    request = _request(tmp_path)
    request.cwd.mkdir(parents=True)
    (request.cwd / "existing.txt").write_text("do not reuse")

    with pytest.raises(ValueError):
        await _collect(ClaudeRuntime(tmp_path), request)

    assert calls == []


async def test_runtime_rejects_resume_until_m2_10(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _mock_query(monkeypatch, [_result()])
    request = _request(tmp_path).model_copy(update={"resume_ref": "sdk-previous"})

    with pytest.raises(ValueError, match="resume"):
        await _collect(ClaudeRuntime(tmp_path), request)

    assert calls == []


def test_claude_runtime_declares_its_provider_and_runtime_ids(tmp_path: Path) -> None:
    runtime = ClaudeRuntime(tmp_path)

    assert runtime.provider_id == "anthropic"
    assert runtime.runtime_id == "claude-agent-sdk"


def test_claude_runtime_declares_its_supported_and_unsupported_capabilities(
    tmp_path: Path,
) -> None:
    runtime = ClaudeRuntime(tmp_path)

    assert runtime.capabilities == RuntimeCapabilities(
        providers=frozenset({"anthropic"}),
        structured_output=True,
        built_in_tools=False,
        mcp=False,
        per_tool_permissions=False,
        hard_budget=True,
        resume=False,
        environments=frozenset({"host"}),
    )
    assert runtime.capabilities.supports("structured_output")
    assert runtime.capabilities.supports("hard_budget")
    assert not runtime.capabilities.supports("resume")
    assert not runtime.capabilities.supports("built_in_tools")
    assert runtime.capabilities.runs_in("host")
    assert not runtime.capabilities.runs_in("container")


@pytest.mark.parametrize(
    "update",
    [{"runtime": "codex-app-server"}, {"provider": "openai"}],
    ids=["other-runtime", "other-provider"],
)
async def test_runtime_refuses_a_request_for_another_runtime_or_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, update: dict[str, str]
) -> None:
    calls = _mock_query(monkeypatch, [_result()])
    request = _request(tmp_path).model_copy(update=update)

    with pytest.raises(ValueError, match=r"runtime|provider"):
        await _collect(ClaudeRuntime(tmp_path), request)

    assert calls == []


async def test_runtime_requires_the_state_dir_named_by_its_runtime_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _mock_query(monkeypatch, [_result()])
    request = _request(tmp_path)
    legacy = request.model_copy(update={"state_dir": request.cwd / "claude"})

    with pytest.raises(ValueError, match="state_dir"):
        await _collect(ClaudeRuntime(tmp_path), legacy)

    assert calls == []
