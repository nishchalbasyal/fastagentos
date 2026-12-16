import uuid

import pytest

from agentos.infrastructure.checks import CheckRun, CheckSpec, FakeCheckRunner

WORKSPACE = uuid.uuid4()
TESTS = CheckSpec(name="tests", command="pytest", required=True)
FAILED = CheckRun(
    status="failed", exit_code=1, duration_ms=5, summary="1 failed", failed_tests=("t1",)
)
PASSED = CheckRun(status="passed", exit_code=0, duration_ms=4, summary="ok", failed_tests=())


async def test_fake_returns_scripted_runs_in_order_and_records_calls() -> None:
    runner = FakeCheckRunner({"tests": [FAILED, PASSED]})

    assert await runner.run(WORKSPACE, TESTS) == FAILED
    assert await runner.rerun_failed(WORKSPACE, TESTS, ("t1",)) == PASSED
    assert runner.calls == [("run", "tests", ()), ("rerun_failed", "tests", ("t1",))]


async def test_fake_raises_scripted_exception() -> None:
    runner = FakeCheckRunner({"tests": [TimeoutError("check timed out")]})

    with pytest.raises(TimeoutError, match="check timed out"):
        await runner.run(WORKSPACE, TESTS)


async def test_fake_fails_loudly_when_script_runs_out() -> None:
    runner = FakeCheckRunner({"tests": [PASSED]})
    await runner.run(WORKSPACE, TESTS)

    with pytest.raises(AssertionError, match="tests"):
        await runner.run(WORKSPACE, TESTS)
    with pytest.raises(AssertionError, match="lint"):
        await runner.run(WORKSPACE, CheckSpec(name="lint", command="ruff", required=False))
