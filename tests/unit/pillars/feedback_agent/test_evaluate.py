import uuid
from decimal import Decimal

import pytest

from agentos.infrastructure.checks import CheckRun, CheckStep, FakeCheckRunner
from agentos.pillars.feedback_agent.agent import FeedbackAgentService
from agentos.pillars.feedback_agent.interface import CheckRequest, EvaluationRequest
from agentos.pillars.session_manager.interface import SessionResult
from tests.unit.pillars.feedback_agent.fakes import (
    FakeBus,
    FakeRepo,
    FakeSessions,
    FakeStore,
    review_result,
)

CRITERIA = ("prints a greeting", "keeps tests green")
PASSED = CheckRun(status="passed", exit_code=0, duration_ms=3, summary="ok")
FAILED = CheckRun(
    status="failed", exit_code=1, duration_ms=3, summary="1 failed", failed_tests=("t",)
)
CRASHED = CheckRun(status="crashed", exit_code=None, duration_ms=3, summary="died")


def review(*statuses: str) -> SessionResult:
    return review_result(
        structured_output={
            "criteria": [
                {"criterion": c, "status": s, "detail": "seen in diff"}
                for c, s in zip(CRITERIA, statuses, strict=True)
            ]
        }
    )


ACCEPT = review("met", "met")


def request() -> EvaluationRequest:
    return EvaluationRequest(
        project_id=uuid.uuid4(),
        task_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        agent_version_id=uuid.uuid4(),
        evaluated_commit="b" * 40,
        acceptance_criteria=CRITERIA,
        checks=(CheckRequest(name="tests", command="pytest"),),
        attempt=1,
    )


def service(
    repo: FakeRepo | None = None,
    reviews: list[SessionResult | Exception] | None = None,
    checks: list[CheckStep] | None = None,
) -> tuple[FeedbackAgentService, FakeSessions, FakeStore, FakeBus]:
    sessions = FakeSessions([ACCEPT] if reviews is None else reviews)
    store, bus = FakeStore(), FakeBus()
    agent = FeedbackAgentService(
        repo=repo or FakeRepo(),
        sessions=sessions,
        checks=FakeCheckRunner({"tests": [PASSED] if checks is None else checks}),
        store=store,
        bus=bus,
        review_model="review-model",
        review_budget_usd=Decimal("0.50"),
        review_max_turns=4,
        review_timeout_s=120.0,
    )
    return agent, sessions, store, bus


async def test_scope_violation_is_fail() -> None:
    agent, _, _, _ = service(repo=FakeRepo(violations=("secrets/key.txt",)), reviews=[])
    result = await agent.evaluate(request())

    assert result.verdict == "fail"
    assert [(f.kind, f.file) for f in result.findings if f.kind == "scope"] == [
        ("scope", "secrets/key.txt")
    ]


async def test_required_check_failure_is_needs_changes() -> None:
    agent, _, _, _ = service(checks=[FAILED, FAILED])
    result = await agent.evaluate(request())

    assert result.verdict == "needs_changes"
    assert [r.status for r in result.check_results] == ["failed"]


async def test_review_rejection_is_needs_changes() -> None:
    agent, _, _, _ = service(reviews=[review("met", "not_met")])
    result = await agent.evaluate(request())

    assert result.verdict == "needs_changes"
    rejected = [f for f in result.findings if f.kind == "criterion" and f.status == "not_met"]
    assert [f.criterion for f in rejected] == ["keeps tests green"]


async def test_everything_passing_is_pass() -> None:
    agent, _, store, bus = service()
    result = await agent.evaluate(request())

    assert result.verdict == "pass"
    assert result.flags == ()
    assert store.records[result.evaluation_id].verdict == "pass"
    assert [e.type for e in bus.events] == [
        "feedback.evaluation.started",
        "feedback.evaluation.completed",
    ]
    assert bus.events[1].payload["verdict"] == "pass"
    assert all(e.actor == "feedback_agent" for e in bus.events)


async def test_invalid_review_is_retried_once_then_review_unavailable() -> None:
    invalid = review_result(structured_output={"criteria": "looks fine"})
    agent, sessions, store, _ = service(reviews=[invalid, review_result()])
    result = await agent.evaluate(request())

    assert len(sessions.specs) == 2
    assert result.verdict == "pass"
    assert result.flags == ("review_unavailable",)
    assert len(store.records[result.evaluation_id].session_ids) == 2

    agent, sessions, _, _ = service(reviews=[invalid, ACCEPT])
    assert (await agent.evaluate(request())).flags == ()


async def test_budget_exhausted_review_is_review_unavailable() -> None:
    agent, sessions, _, _ = service(reviews=[review_result(status="budget_exhausted")])
    result = await agent.evaluate(request())

    assert len(sessions.specs) == 1
    assert result.verdict == "pass"
    assert result.flags == ("review_unavailable",)


@pytest.mark.parametrize(
    "case",
    ["repo_error", "session_error", "review_failed", "review_timed_out", "double_crash"],
)
async def test_evaluator_errors_are_error_never_specialist_failures(case: str) -> None:
    repo = FakeRepo(error=RuntimeError("git broke")) if case == "repo_error" else None
    scripted: dict[str, list[SessionResult | Exception]] = {
        "session_error": [RuntimeError("session store down")],
        "review_failed": [review_result(status="failed", failure_reason="runtime died")],
        "review_timed_out": [review_result(status="timed_out")],
    }
    reviews = scripted.get(case, [ACCEPT])
    checks: list[CheckStep] = [CRASHED, CRASHED] if case == "double_crash" else [FAILED, FAILED]

    agent, _, store, bus = service(repo=repo, reviews=reviews, checks=checks)
    result = await agent.evaluate(request())

    assert result.verdict == "error"
    assert any(f.kind == "evaluator" for f in result.findings)
    assert store.records[result.evaluation_id].verdict == "error"
    assert bus.events[-1].payload["verdict"] == "error"


async def test_review_session_has_no_workspace_and_feedback_review_role() -> None:
    agent, sessions, _, _ = service()
    req = request()
    await agent.evaluate(req)

    [spec] = sessions.specs
    assert spec.role == "feedback_review"
    assert spec.workspace_id is None
    assert spec.agent_instance_id is None
    assert (spec.project_id, spec.task_id) == (req.project_id, req.task_id)
    assert (spec.model, spec.budget_usd, spec.max_turns) == ("review-model", Decimal("0.50"), 4)
    assert spec.output_schema is not None
    assert all(criterion in spec.prompt for criterion in CRITERIA)


async def test_forbidden_content_skips_the_review() -> None:
    secret_diff = (
        b"diff --git a/app.py b/app.py\n+++ b/app.py\n+KEY = 'sk-ant-api03-supersecretvalue'\n"
    )
    agent, sessions, _, _ = service(repo=FakeRepo(diff=secret_diff), reviews=[])
    result = await agent.evaluate(request())

    assert result.verdict == "needs_changes"
    assert "forbidden_content" in result.flags
    assert "review_unavailable" not in result.flags
    assert sessions.specs == []
