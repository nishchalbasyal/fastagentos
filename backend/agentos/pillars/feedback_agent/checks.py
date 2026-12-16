"""Check policy: a failure is re-run once, a crash is retried once."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from agentos.core.secret_patterns import find_secret
from agentos.infrastructure.checks import CheckRun, CheckRunner, CheckSpec
from agentos.pillars.feedback_agent.interface import CheckRequest, CheckResult, Flag


@dataclass(frozen=True)
class CheckOutcome:
    results: tuple[CheckResult, ...]
    required_failed: bool
    evaluator_broke: bool
    flags: tuple[Flag, ...]


def _crash(error: Exception) -> CheckRun:
    return CheckRun(
        status="crashed",
        exit_code=None,
        duration_ms=0,
        summary=f"runner error: {type(error).__name__}",
    )


async def _run(runner: CheckRunner, workspace_id: uuid.UUID, spec: CheckSpec) -> CheckRun:
    try:
        return await runner.run(workspace_id, spec)
    except Exception as error:  # a runner exception is a crash, never a Specialist failure
        return _crash(error)


async def _rerun(
    runner: CheckRunner, workspace_id: uuid.UUID, spec: CheckSpec, failed_tests: tuple[str, ...]
) -> CheckRun:
    try:
        if failed_tests:
            return await runner.rerun_failed(workspace_id, spec, failed_tests)
        return await runner.run(workspace_id, spec)
    except Exception as error:
        return _crash(error)


def _safe_summary(summary: str) -> str:
    """A runner summary, unless it holds a likely secret: then only the rule is kept."""
    rule = find_secret(summary.encode("utf-8", "replace"))
    return summary if rule is None else f"[redacted: likely secret ({rule})]"


def _result(
    request: CheckRequest, run: CheckRun, status: str, runs: int, duration: int
) -> CheckResult:
    return CheckResult.model_validate(
        {
            "name": request.name,
            "command": request.command,
            "required": request.required,
            "status": status,
            "exit_code": run.exit_code,
            "duration_ms": duration,
            "summary": _safe_summary(run.summary),
            "runs": runs,
        }
    )


async def run_checks(
    runner: CheckRunner, workspace_id: uuid.UUID, checks: Sequence[CheckRequest]
) -> CheckOutcome:
    """Run each check under the retry rules of CORE_PILLARS §7."""
    results: list[CheckResult] = []
    required_failed = evaluator_broke = False
    flags: list[Flag] = []
    for request in checks:
        spec = CheckSpec(name=request.name, command=request.command, required=request.required)
        run = await _run(runner, workspace_id, spec)
        runs, duration = 1, run.duration_ms
        if run.status == "crashed":
            run = await _run(runner, workspace_id, spec)
            runs, duration = runs + 1, duration + run.duration_ms
        status: str = run.status
        if run.status == "failed":
            rerun = await _rerun(runner, workspace_id, spec, run.failed_tests)
            runs, duration = runs + 1, duration + rerun.duration_ms
            if rerun.status == "passed":
                status, run = "flaky", rerun
                flags.append("flaky")
            elif rerun.status == "crashed":
                status, run = "crashed", rerun
        if status == "crashed":
            if request.required:
                evaluator_broke = True
            else:
                status = "unavailable"
                flags.append("check_unavailable")
        elif status == "failed" and request.required:
            required_failed = True
        results.append(_result(request, run, status, runs, duration))
    return CheckOutcome(
        results=tuple(results),
        required_failed=required_failed,
        evaluator_broke=evaluator_broke,
        flags=tuple(dict.fromkeys(flags)),
    )
