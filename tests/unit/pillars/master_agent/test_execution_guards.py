"""tick() and approval guards: one dispatch per Task, provisioning retries, findings, budget."""

import asyncio
import uuid
from decimal import Decimal

import pytest

from agentos.infrastructure.events.model import Event
from agentos.pillars.feedback_agent.interface import (
    EvaluationRequest,
    EvaluationResult,
    Finding,
)
from agentos.pillars.master_agent.interface import ProvisioningFailedError
from agentos.pillars.multi_agent_manager.interface import (
    AgentInstanceRef,
    ApprovedTaskRoster,
    Assignment,
)
from agentos.pillars.repo_manager.interface import IntegrationResult, RepositoryRef
from agentos.pillars.session_manager.interface import SessionResult
from tests.unit.pillars.master_agent.test_execution import make_executing_agent, worker_result
from tests.unit.pillars.master_agent.test_planning import plan_payload

ANOTHER_TICK = "another tick is running for this Project"


def _worker_specs(sessions: object) -> list[object]:
    return [spec for spec in sessions.specs if spec.role == "worker"]  # type: ignore[attr-defined]


async def test_concurrent_ticks_dispatch_a_task_once(monkeypatch: pytest.MonkeyPatch) -> None:
    agent, _, bus, roster, _, feedback, sessions, project_id = await make_executing_agent(
        plan_payload_value=plan_payload()
    )
    original = roster.assign

    async def slow_assign(task_id: uuid.UUID) -> Assignment:
        # Real assignment waits on the database; let the other tick run meanwhile.
        for _ in range(5):
            await asyncio.sleep(0)
        return await original(task_id)

    monkeypatch.setattr(roster, "assign", slow_assign)

    results = await asyncio.gather(agent.tick(project_id), agent.tick(project_id))

    assert len(_worker_specs(sessions)) == 1
    assert sum(len(result.dispatched) for result in results) == 1
    assert [result.reason for result in results].count(ANOTHER_TICK) == 1
    assert len(feedback.requests) == 1
    assert sum(e.type == "master.task.dispatched" for e in bus.events) == 1


async def test_a_task_blocked_by_a_session_event_is_not_overwritten_by_tick(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent, _, _, _, repo, feedback, sessions, project_id = await make_executing_agent(
        plan_payload_value=plan_payload()
    )
    original_wait = sessions.wait

    async def wait_after_failure_event(session_id: uuid.UUID) -> SessionResult:
        task = (await agent.plan_view(project_id)).tasks[0]
        await agent.on_event(
            Event(
                type="session.failed",
                actor="session_manager",
                project_id=project_id,
                task_id=task.task_id,
                session_id=session_id,
                payload={"reason": "runtime crashed"},
            )
        )
        return await original_wait(session_id)

    monkeypatch.setattr(sessions, "wait", wait_after_failure_event)

    result = await agent.tick(project_id)

    task = (await agent.plan_view(project_id)).tasks[0]
    assert task.status == "blocked"
    assert task.blocked_reason == "runtime crashed"
    assert result.completed == ()
    assert feedback.requests == []
    assert repo.integrated == []


async def test_failed_recruitment_is_escalated_and_retried_by_tick(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent, _, bus, roster, _, _, _, project_id = await make_executing_agent(
        plan_payload_value=plan_payload(), approved=False
    )
    calls = 0

    async def flaky_recruit(
        project: uuid.UUID, approved: ApprovedTaskRoster
    ) -> list[AgentInstanceRef]:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database unavailable")
        return []

    monkeypatch.setattr(roster, "recruit_task_roster", flaky_recruit)
    plan = await agent.plan_view(project_id)

    with pytest.raises(ProvisioningFailedError):
        await agent.decide_plan(project_id, plan.plan_id, "approve")

    assert (await agent.project_view(project_id)).status == "executing"
    assert await agent.approval_record(project_id) is not None
    assert (await agent.plan_view(project_id)).workforce_recruited_at is None
    assert any(
        e.type == "master.project.escalated" and "Workforce" in str(e.payload["reason"])
        for e in bus.events
    )

    result = await agent.tick(project_id)

    assert calls == 2
    assert result.completed
    assert (await agent.plan_view(project_id)).workforce_recruited_at is not None
    await agent.tick(project_id)
    assert calls == 2


async def test_failed_preparation_is_retried_without_recruiting_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent, _, _, roster, _, _, _, project_id = await make_executing_agent(
        plan_payload_value=plan_payload(), approved=False
    )
    preparer = agent.repo_preparer
    assert preparer is not None
    original_prepare = preparer.prepare
    original_recruit = roster.recruit_task_roster
    prepare_calls = 0
    recruit_calls = 0

    async def flaky_prepare(
        project: uuid.UUID, repo_path: object, base_branch: str, slug: str
    ) -> RepositoryRef:
        nonlocal prepare_calls
        prepare_calls += 1
        if prepare_calls == 1:
            raise ValueError("git is busy")
        return await original_prepare(project, repo_path, base_branch, slug)  # type: ignore[arg-type]

    async def counted_recruit(
        project: uuid.UUID, approved: ApprovedTaskRoster
    ) -> list[AgentInstanceRef]:
        nonlocal recruit_calls
        recruit_calls += 1
        return await original_recruit(project, approved)

    monkeypatch.setattr(preparer, "prepare", flaky_prepare)
    monkeypatch.setattr(roster, "recruit_task_roster", counted_recruit)
    plan = await agent.plan_view(project_id)

    with pytest.raises(ProvisioningFailedError):
        await agent.decide_plan(project_id, plan.plan_id, "approve")
    after_approval = await agent.plan_view(project_id)
    assert after_approval.workforce_recruited_at is not None
    assert after_approval.repository_prepared_at is None

    result = await agent.tick(project_id)

    assert result.completed
    assert prepare_calls == 2
    assert recruit_calls == 1


async def test_tick_does_not_dispatch_while_provisioning_keeps_failing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent, _, _, roster, _, _, sessions, project_id = await make_executing_agent(
        plan_payload_value=plan_payload(), approved=False
    )

    async def broken_recruit(
        project: uuid.UUID, approved: ApprovedTaskRoster
    ) -> list[AgentInstanceRef]:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(roster, "recruit_task_roster", broken_recruit)
    plan = await agent.plan_view(project_id)
    with pytest.raises(ProvisioningFailedError):
        await agent.decide_plan(project_id, plan.plan_id, "approve")

    result = await agent.tick(project_id)

    assert result.dispatched == ()
    assert result.escalated is True
    assert result.reason is not None and result.reason.startswith("provisioning failed")
    assert _worker_specs(sessions) == []
    assert roster.assign_calls == []


async def test_findings_from_needs_changes_reach_the_next_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent, _, _, _, _, feedback, sessions, project_id = await make_executing_agent(
        plan_payload_value=plan_payload()
    )
    verdicts = iter(["needs_changes", "pass"])

    async def evaluate(req: EvaluationRequest) -> EvaluationResult:
        feedback.requests.append(req)
        verdict = next(verdicts)
        findings = (
            (
                Finding(
                    kind="criterion",
                    status="not_met",
                    detail="search ignores upper-case letters",
                    criterion="Search is case-insensitive",
                ),
                Finding(
                    kind="scope",
                    status="violation",
                    detail="outside the write scope",
                    file="README.md",
                ),
                Finding(kind="check", status="info", detail="lint: clean"),
            )
            if verdict == "needs_changes"
            else ()
        )
        return EvaluationResult(evaluation_id=uuid.uuid4(), verdict=verdict, findings=findings)

    monkeypatch.setattr(feedback, "evaluate", evaluate)

    await agent.tick(project_id)
    retried = (await agent.plan_view(project_id)).tasks[0]
    assert retried.review_findings == (
        "Search is case-insensitive: search ignores upper-case letters",
        "README.md: outside the write scope",
    )
    await agent.tick(project_id)

    first, second = _worker_specs(sessions)
    assert "Findings from the previous attempt" not in first.prompt  # type: ignore[attr-defined]
    assert "search ignores upper-case letters" in second.prompt  # type: ignore[attr-defined]
    assert "README.md: outside the write scope" in second.prompt  # type: ignore[attr-defined]
    assert "lint: clean" not in second.prompt  # type: ignore[attr-defined]
    done = (await agent.plan_view(project_id)).tasks[0]
    assert done.status == "done"
    assert done.review_findings == ()


async def test_a_merge_conflict_is_explained_to_the_next_attempt() -> None:
    agent, _, _, _, _, _, sessions, project_id = await make_executing_agent(
        plan_payload_value=plan_payload(),
        worker_results=[worker_result(), worker_result()],
        integrations=[
            IntegrationResult(status="conflicted", conflicts=("src/a.py",)),
            IntegrationResult(status="integrated", commit="c" * 40),
        ],
    )
    await agent.tick(project_id)
    await agent.tick(project_id)

    _, second = _worker_specs(sessions)
    assert "merge conflict" in second.prompt  # type: ignore[attr-defined]
    assert "src/a.py" in second.prompt  # type: ignore[attr-defined]


async def test_worker_budget_is_capped_by_the_remaining_project_budget() -> None:
    agent, store, _, _, _, _, sessions, project_id = await make_executing_agent(
        plan_payload_value=plan_payload()
    )
    task = (await agent.plan_view(project_id)).tasks[0]
    assert task.estimated_cost_usd == Decimal("2")
    await store.add_spent(project_id, Decimal("19.25"))

    await agent.tick(project_id)

    [spec] = _worker_specs(sessions)
    assert spec.budget_usd == Decimal("0.75")  # type: ignore[attr-defined]


async def test_a_failure_event_during_the_snapshot_wins_over_tick(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent, _, _, _, repo, feedback, _, project_id = await make_executing_agent(
        plan_payload_value=plan_payload()
    )
    original_snapshot = repo.snapshot

    async def snapshot_after_failure_event(workspace_id: uuid.UUID, message: str) -> str | None:
        task = (await agent.plan_view(project_id)).tasks[0]
        await agent.on_event(
            Event(
                type="session.interrupted",
                actor="session_manager",
                project_id=project_id,
                task_id=task.task_id,
                session_id=task.session_id,
                payload={"reason": "user interrupted"},
            )
        )
        return await original_snapshot(workspace_id, message)

    monkeypatch.setattr(repo, "snapshot", snapshot_after_failure_event)

    result = await agent.tick(project_id)

    task = (await agent.plan_view(project_id)).tasks[0]
    assert task.status == "blocked"
    assert task.blocked_reason == "user interrupted"
    assert result.completed == ()
    assert feedback.requests == []
