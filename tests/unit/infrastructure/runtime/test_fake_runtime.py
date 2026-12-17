"""The scripted fake model behind the AgentRuntime interface (no network, SDK or database)."""

import asyncio
from decimal import Decimal
from pathlib import Path

import pytest

from agentos.infrastructure.runtime import (
    AgentRuntime,
    FakeRuntime,
    Hang,
    Raise,
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
    RuntimeResult,
    TextDelta,
    UsageUpdate,
)


def _request(tmp_path: Path) -> RuntimeRequest:
    return RuntimeRequest(
        prompt="Plan the project.",
        system_prompt="You are the Master Agent.",
        model="claude-haiku-5-5",
        output_schema={"type": "object", "properties": {"steps": {"type": "array"}}},
        max_turns=3,
        max_budget_usd=Decimal("0.10"),
        provider="fake",
        runtime="fake",
        state_dir=tmp_path / "fake",
        cwd=tmp_path,
    )


async def _collect(runtime: AgentRuntime, request: RuntimeRequest) -> list[RuntimeEvent]:
    return [event async for event in runtime.run(request)]


async def test_fake_runtime_streams_scripted_events_then_result(tmp_path: Path) -> None:
    result = RuntimeResult(
        status="completed",
        final_text='{"steps": ["a"]}',
        structured_output={"steps": ["a"]},
        cost_usd=Decimal("0.012"),
        turns=2,
        runtime_session_ref="sdk-1",
        input_tokens=100,
        output_tokens=20,
    )
    script: list[RuntimeEvent] = [
        TextDelta(text="Plan"),
        UsageUpdate(cost_usd=Decimal("0.005"), turns=1, input_tokens=60, output_tokens=5),
        TextDelta(text="ning"),
        result,
    ]
    runtime = FakeRuntime(script)  # _collect takes it as an AgentRuntime
    request = _request(tmp_path)

    events = await _collect(runtime, request)

    assert events == script
    assert not runtime.hanging.is_set()
    assert [e.kind for e in events] == ["text_delta", "usage", "text_delta", "result"]
    final = events[-1]
    assert isinstance(final, RuntimeResult)
    assert final.status == "completed"
    assert final.structured_output == {"steps": ["a"]}
    assert (final.cost_usd, final.turns) == (Decimal("0.012"), 2)


async def _final(runtime: AgentRuntime, request: RuntimeRequest) -> RuntimeResult:
    events = await _collect(runtime, request)
    results = [e for e in events if isinstance(e, RuntimeResult)]
    assert len(results) == 1, "a run ends with exactly one result"
    assert events[-1] is results[0]
    return results[0]


async def test_fake_runtime_reports_scripted_failure(tmp_path: Path) -> None:
    runtime = FakeRuntime(
        [TextDelta(text="partial"), RuntimeResult(status="failed", error_kind="ProviderError")]
    )
    final = await _final(runtime, _request(tmp_path))
    assert final.status == "failed"
    assert final.error_kind == "ProviderError"
    assert final.structured_output is None


async def test_fake_runtime_reports_budget_exhaustion(tmp_path: Path) -> None:
    runtime = FakeRuntime(
        [
            UsageUpdate(cost_usd=Decimal("0.06"), turns=1),
            UsageUpdate(cost_usd=Decimal("0.11"), turns=2),
            RuntimeResult(status="budget_exhausted", cost_usd=Decimal("0.11"), turns=2),
        ]
    )
    final = await _final(runtime, _request(tmp_path))
    assert final.status == "budget_exhausted"
    assert (final.cost_usd, final.turns) == (Decimal("0.11"), 2)


async def test_fake_runtime_reports_max_turns(tmp_path: Path) -> None:
    runtime = FakeRuntime([RuntimeResult(status="max_turns", cost_usd=Decimal("0.02"), turns=3)])
    final = await _final(runtime, _request(tmp_path))
    assert final.status == "max_turns"
    assert final.turns == 3


async def test_fake_runtime_records_each_request(tmp_path: Path) -> None:
    runtime = FakeRuntime([RuntimeResult(status="completed")])
    first, second = _request(tmp_path), _request(tmp_path / "other")
    await _collect(runtime, first)
    await _collect(runtime, second)
    assert runtime.requests == [first, second]


@pytest.mark.parametrize(
    "script",
    [
        pytest.param([], id="empty"),
        pytest.param(
            [TextDelta(text="a"), UsageUpdate(cost_usd=Decimal(0), turns=1)], id="no-result"
        ),
        pytest.param(
            [RuntimeResult(status="completed"), TextDelta(text="late")], id="result-not-last"
        ),
        pytest.param(
            [RuntimeResult(status="completed"), RuntimeResult(status="failed")], id="two-results"
        ),
        pytest.param([Hang(), RuntimeResult(status="completed")], id="hang-not-last"),
        pytest.param([Raise(OSError()), RuntimeResult(status="completed")], id="raise-not-last"),
    ],
)
def test_fake_runtime_rejects_invalid_script(script: list[RuntimeEvent]) -> None:
    with pytest.raises(ValueError, match="script"):
        FakeRuntime(script)


async def test_fake_runtime_stops_when_consumer_is_cancelled(tmp_path: Path) -> None:
    runtime = FakeRuntime([TextDelta(text="working"), Hang()])
    seen: list[RuntimeEvent] = []

    async def consume() -> None:
        async for event in runtime.run(_request(tmp_path)):
            seen.append(event)

    consumer = asyncio.create_task(consume())
    # A caller that cannot see the stream (the Session Manager consumes it) waits for this.
    await asyncio.wait_for(runtime.hanging.wait(), timeout=2)
    assert seen == [TextDelta(text="working")]
    assert not runtime.cancelled
    consumer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await consumer
    assert runtime.cancelled
    assert seen == [TextDelta(text="working")]


async def test_fake_runtime_that_hangs_never_finishes_on_its_own(tmp_path: Path) -> None:
    runtime = FakeRuntime([Hang()])
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await _collect(runtime, _request(tmp_path))
    assert runtime.cancelled


async def test_fake_runtime_raises_scripted_runtime_error(tmp_path: Path) -> None:
    error = ConnectionError("upstream refused key sk-ant-sentinel")
    runtime = FakeRuntime([TextDelta(text="partial"), Raise(error)])
    seen: list[RuntimeEvent] = []
    with pytest.raises(ConnectionError) as raised:
        async for event in runtime.run(_request(tmp_path)):
            seen.append(event)
    assert raised.value is error
    assert seen == [TextDelta(text="partial")]
    assert not runtime.cancelled


def test_fake_runtime_declares_fake_ids_by_default() -> None:
    runtime = FakeRuntime([RuntimeResult(status="completed")])

    assert (runtime.provider_id, runtime.runtime_id) == ("fake", "fake")


def test_fake_runtime_can_stand_in_for_a_named_runtime() -> None:
    runtime = FakeRuntime(
        [RuntimeResult(status="completed")],
        provider_id="anthropic",
        runtime_id="claude-agent-sdk",
    )

    assert (runtime.provider_id, runtime.runtime_id) == ("anthropic", "claude-agent-sdk")


@pytest.mark.parametrize(
    "update",
    [{"runtime": "claude-agent-sdk"}, {"provider": "anthropic"}],
    ids=["other-runtime", "other-provider"],
)
async def test_fake_runtime_refuses_a_request_for_another_runtime_or_provider(
    tmp_path: Path, update: dict[str, str]
) -> None:
    runtime = FakeRuntime([RuntimeResult(status="completed")])
    request = _request(tmp_path).model_copy(update=update)

    with pytest.raises(ValueError, match=r"runtime|provider"):
        await _collect(runtime, request)

    assert runtime.requests == []


def test_fake_runtime_declares_every_capability_by_default() -> None:
    runtime = FakeRuntime([RuntimeResult(status="completed")])

    capabilities = runtime.capabilities
    assert capabilities.providers == frozenset({"fake"})
    assert capabilities.environments == frozenset({"host", "container"})
    assert capabilities.supports("structured_output")
    assert capabilities.supports("built_in_tools")
    assert capabilities.supports("mcp")
    assert capabilities.supports("per_tool_permissions")
    assert capabilities.supports("hard_budget")
    assert capabilities.supports("resume")
    assert capabilities.runs_in("host")
    assert capabilities.runs_in("container")


def test_fake_runtime_can_declare_limited_capabilities() -> None:
    capabilities = RuntimeCapabilities(
        providers=frozenset({"fake"}),
        structured_output=True,
        built_in_tools=False,
        mcp=False,
        per_tool_permissions=False,
        hard_budget=True,
        resume=False,
        environments=frozenset({"host"}),
    )
    runtime = FakeRuntime([RuntimeResult(status="completed")], capabilities=capabilities)

    assert runtime.capabilities is capabilities
    assert runtime.capabilities.supports("structured_output")
    assert not runtime.capabilities.supports("resume")
    assert not runtime.capabilities.supports("built_in_tools")
    assert runtime.capabilities.runs_in("host")
    assert not runtime.capabilities.runs_in("container")


def test_fake_runtime_default_providers_follow_its_provider_id() -> None:
    runtime = FakeRuntime(
        [RuntimeResult(status="completed")],
        provider_id="anthropic",
        runtime_id="claude-agent-sdk",
    )

    assert runtime.capabilities.providers == frozenset({"anthropic"})
