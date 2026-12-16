import uuid

from agentos.infrastructure.checks import CheckRun, FakeCheckRunner
from agentos.pillars.feedback_agent.checks import run_checks
from agentos.pillars.feedback_agent.interface import CheckRequest

WORKSPACE = uuid.uuid4()
TESTS = CheckRequest(name="tests", command="pytest")
LINT = CheckRequest(name="lint", command="ruff check", required=False)
PASSED = CheckRun(status="passed", exit_code=0, duration_ms=3, summary="ok")
FAILED = CheckRun(
    status="failed", exit_code=1, duration_ms=3, summary="1 failed", failed_tests=("t_a",)
)
CRASHED = CheckRun(status="crashed", exit_code=None, duration_ms=3, summary="container died")


async def test_failed_check_reruns_only_failed_tests_once() -> None:
    runner = FakeCheckRunner({"tests": [FAILED, FAILED]})

    await run_checks(runner, WORKSPACE, [TESTS])

    assert runner.calls == [("run", "tests", ()), ("rerun_failed", "tests", ("t_a",))]


async def test_flaky_check_passes_and_is_flagged() -> None:
    outcome = await run_checks(FakeCheckRunner({"tests": [FAILED, PASSED]}), WORKSPACE, [TESTS])

    assert [(r.status, r.runs) for r in outcome.results] == [("flaky", 2)]
    assert not outcome.required_failed
    assert not outcome.evaluator_broke
    assert outcome.flags == ("flaky",)


async def test_persistent_failure_counts() -> None:
    outcome = await run_checks(FakeCheckRunner({"tests": [FAILED, FAILED]}), WORKSPACE, [TESTS])

    assert [r.status for r in outcome.results] == ["failed"]
    assert outcome.required_failed
    assert not outcome.evaluator_broke


async def test_crash_is_retried_once_then_breaks_the_evaluator() -> None:
    recovered = await run_checks(FakeCheckRunner({"tests": [CRASHED, PASSED]}), WORKSPACE, [TESTS])
    assert [(r.status, r.runs) for r in recovered.results] == [("passed", 2)]
    assert not recovered.evaluator_broke

    runner = FakeCheckRunner({"tests": [TimeoutError("timed out"), CRASHED]})
    broken = await run_checks(runner, WORKSPACE, [TESTS])
    assert [r.status for r in broken.results] == ["crashed"]
    assert broken.evaluator_broke
    assert not broken.required_failed
    assert len(runner.calls) == 2


async def test_optional_check_failure_and_crash_do_not_change_the_verdict() -> None:
    failed = await run_checks(FakeCheckRunner({"lint": [FAILED, FAILED]}), WORKSPACE, [LINT])
    assert [r.status for r in failed.results] == ["failed"]
    assert not failed.required_failed and not failed.evaluator_broke

    crashed = await run_checks(FakeCheckRunner({"lint": [CRASHED, CRASHED]}), WORKSPACE, [LINT])
    assert [r.status for r in crashed.results] == ["unavailable"]
    assert not crashed.evaluator_broke
    assert crashed.flags == ("check_unavailable",)


async def test_secret_in_a_check_summary_is_redacted() -> None:
    leaky = CheckRun(
        status="failed",
        exit_code=1,
        duration_ms=3,
        summary="AssertionError: 'AKIAABCDEFGHIJKLMNOP' != ''",
        failed_tests=("t_a",),
    )
    outcome = await run_checks(FakeCheckRunner({"tests": [leaky, leaky]}), WORKSPACE, [TESTS])

    [result] = outcome.results
    assert "AKIA" not in result.model_dump_json()
    assert result.summary.startswith("[redacted: likely secret")
