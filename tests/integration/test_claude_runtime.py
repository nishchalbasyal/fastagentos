import os
import time
from decimal import Decimal
from pathlib import Path

import pytest
from jsonschema import validate  # type: ignore[import-untyped]

from agentos.infrastructure.runtime import RuntimeRequest, RuntimeResult
from agentos.infrastructure.runtime.claude import ClaudeRuntime


@pytest.mark.integration
async def test_real_structured_output_within_budget(tmp_path: Path) -> None:
    if os.environ.get("AGENTOS_RUN_REAL_MODEL_TESTS") != "1":
        pytest.skip("set AGENTOS_RUN_REAL_MODEL_TESTS=1 to run the real Claude call")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.fail("ANTHROPIC_API_KEY is not set")

    model = os.environ.get("AGENTOS_TEST_MODEL")
    if not model:
        pytest.fail("AGENTOS_TEST_MODEL is not set")

    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    sessions_root = tmp_path / "sessions"
    cwd = sessions_root / "real-call"
    request = RuntimeRequest(
        prompt='Return the JSON object {"answer":"ready"}.',
        system_prompt="Return only the requested structured output.",
        model=model,
        output_schema=schema,
        max_turns=3,
        max_budget_usd=Decimal("0.10"),
        config_dir=cwd / "claude",
        cwd=cwd,
    )
    started = time.perf_counter()
    events = [event async for event in ClaudeRuntime(sessions_root).run(request)]
    latency_ms = (time.perf_counter() - started) * 1000
    result = events[-1]

    assert isinstance(result, RuntimeResult)
    assert result.status == "completed"
    assert result.structured_output is not None
    validate(instance=result.structured_output, schema=schema)
    assert result.cost_usd > 0
    print(f"cost_usd={result.cost_usd} latency_ms={latency_ms:.0f}")
