"""tick(): dependencies, retries, budget escalation and conflicts on fakes."""

import uuid
from decimal import Decimal
from pathlib import Path

import pytest

from agentos.pillars.feedback_agent.interface import EvaluationRequest, EvaluationResult
from agentos.pillars.master_agent.interface import ProjectRequest
from agentos.pillars.master_agent.service import MasterAgentService
from agentos.pillars.multi_agent_manager.interface import (
    AgentInstanceRef,
    ApprovedTaskRoster,
    Assignment,
    TaskRequirement,
    TaskRosterEntry,
    TaskRosterProposal,
    WorkerSpec,
)
from agentos.pillars.repo_manager.interface import IntegrationResult, Workspace
from agentos.pillars.session_manager.interface import SessionResult
from tests.unit.pillars.master_agent.fakes import (
    FakeBus,
    FakeRepo,
    FakeSessions,
    FakeStore,
    questions_result,
)
from tests.unit.pillars.master_agent.test_approval import FakeRepoPreparer, two_task_payload
from tests.unit.pillars.master_agent.test_planning import plan_payload, plan_result

REQUEST = ProjectRequest(
    name="Recipe Box",
    goal="Save and search recipes.",
    repo_path="/unused/recipe-box",
    base_branch="main",
    budget_usd=Decimal("20"),
)
VERSION_ID = uuid.UUID("01890000-0000-7000-8000-000000000601")


def worker_result(**overrides: object) -> SessionResult:
    values: dict[str, object] = {
        "status": "completed",
        "cost_usd": Decimal("0.10"),
        "turns": 1,
    }
    values.update(overrides)
    return SessionResult.model_validate(values)


class _RosterManager:
    def __init__(self, decisions: list[Assignment] | None = None) -> None:
        self.decisions = list(decisions or [])
        self.assign_calls: list[uuid.UUID] = []
        self.spec_calls: list[tuple[uuid.UUID, uuid.UUID]] = []
        self.released: list[uuid.UUID] = []
        self._instances: dict[uuid.UUID, uuid.UUID] = {}

    async def propose_task_roster(self, plan: tuple[TaskRequirement, ...]) -> TaskRosterProposal:
        return TaskRosterProposal(
            entries=tuple(
                TaskRosterEntry(
                    task_id=item.task_id,
                    agent_version_id=VERSION_ID,
                    role="frontend-developer",
                    capabilities=item.required_capabilities,
                    permissions={"filesystem": {"read": ["workspace"]}},
                )
                for item in plan
            ),
            gaps=(),
        )

    async def recruit_task_roster(
        self, project_id: uuid.UUID, roster: ApprovedTaskRoster
    ) -> list[AgentInstanceRef]:
        return []

    async def assign(self, task_id: uuid.UUID) -> Assignment:
        self.assign_calls.append(task_id)
        if self.decisions:
            decision = self.decisions.pop(0)
            if decision.decision == "launch":
                self._instances[task_id] = decision.agent_instance_id or uuid.uuid4()
                return decision
            return decision
        instance_id = uuid.uuid4()
        self._instances[task_id] = instance_id
        return Assignment(
            task_id=task_id,
            agent_instance_id=instance_id,
            decision="launch",
            reason="launched",
        )

    async def worker_spec(self, instance_id: uuid.UUID, task_id: uuid.UUID) -> WorkerSpec:
        self.spec_calls.append((instance_id, task_id))
        return WorkerSpec(
            agent_version_id=VERSION_ID,
            system_prompt="system prompt",
            skills=(),
            model="default",
            tools_requested=(),
            permissions_declared={},
            default_resources={},
        )

    async def release(self, instance_id: uuid.UUID) -> None:
        self.released.append(instance_id)


class _ExecutionRepo:
    def __init__(self, integrations: list[IntegrationResult] | None = None) -> None:
        self.integrations = list(integrations or [])
        self.workspaces: dict[uuid.UUID, Workspace] = {}
        self.created: list[tuple[uuid.UUID, uuid.UUID, list[str]]] = []
        self.snapshots: list[uuid.UUID] = []
        self.integrated: list[uuid.UUID] = []
        self.removed: list[uuid.UUID] = []

    async def create_workspace(
        self, project_id: uuid.UUID, task_id: uuid.UUID, write_paths: list[str]
    ) -> Workspace:
        workspace = Workspace(
            id=uuid.uuid4(),
            task_id=task_id,
            repository_id=uuid.uuid4(),
            path=Path(f"/tmp/ws/{task_id}"),
            branch=f"agentos/test/task-{task_id}",
            base_commit="a" * 40,
            head_commit=None,
            write_paths=tuple(write_paths),
            status="active",
        )
        self.workspaces[workspace.id] = workspace
        self.created.append((project_id, task_id, write_paths))
        return workspace

    async def snapshot(self, workspace_id: uuid.UUID, message: str) -> str | None:
        self.snapshots.append(workspace_id)
        return "b" * 40

    async def integrate(self, workspace_id: uuid.UUID) -> IntegrationResult:
        self.integrated.append(workspace_id)
        if self.integrations:
            return self.integrations.pop(0)
        return IntegrationResult(status="integrated", commit="c" * 40)

    async def remove_workspace(self, workspace_id: uuid.UUID) -> Workspace:
        self.removed.append(workspace_id)
        workspace = self.workspaces[workspace_id]
        updated = Workspace(
            id=workspace.id,
            task_id=workspace.task_id,
            repository_id=workspace.repository_id,
            path=workspace.path,
            branch=workspace.branch,
            base_commit=workspace.base_commit,
            head_commit=workspace.head_commit,
            write_paths=workspace.write_paths,
            status="removed",
        )
        self.workspaces[workspace_id] = updated
        return updated


class _Feedback:
    def __init__(self, verdicts: list[str] | None = None) -> None:
        self.verdicts = list(verdicts or [])
        self.requests: list[EvaluationRequest] = []

    async def evaluate(self, req: EvaluationRequest) -> EvaluationResult:
        self.requests.append(req)
        verdict = self.verdicts.pop(0) if self.verdicts else "pass"
        return EvaluationResult.model_validate({"evaluation_id": uuid.uuid4(), "verdict": verdict})


async def make_executing_agent(
    *,
    plan_payload_value: dict[str, object] | None = None,
    worker_results: list[SessionResult] | None = None,
    verdicts: list[str] | None = None,
    integrations: list[IntegrationResult] | None = None,
    roster_decisions: list[Assignment] | None = None,
    approved: bool = True,
) -> tuple[
    MasterAgentService,
    FakeStore,
    FakeBus,
    _RosterManager,
    _ExecutionRepo,
    _Feedback,
    FakeSessions,
    uuid.UUID,
]:
    sessions = FakeSessions(
        [
            questions_result("Who will use it?"),
            plan_result(plan_payload_value or two_task_payload()),
            *(
                worker_results
                or [worker_result(), worker_result(), worker_result(), worker_result()]
            ),
        ]
    )
    store = FakeStore()
    bus = FakeBus()
    roster = _RosterManager(roster_decisions)
    repo = _ExecutionRepo(integrations)
    feedback = _Feedback(verdicts)
    agent = MasterAgentService(
        repo=FakeRepo(),
        sessions=sessions,
        store=store,
        bus=bus,
        discovery_model="model",
        discovery_budget_usd=Decimal("0.5"),
        discovery_max_turns=4,
        discovery_timeout_s=60.0,
        planning_model="model",
        roster_manager=roster,
        repo_preparer=FakeRepoPreparer(),
        execution_repo=repo,
        feedback=feedback,
    )
    project_id = await agent.start_project(REQUEST)
    [question] = (await agent.project_view(project_id)).questions
    from agentos.pillars.master_agent.interface import DiscoveryAnswer

    await agent.submit_answers(
        project_id, [DiscoveryAnswer(question_id=question.question_id, answer="Me")]
    )
    plan = await agent.propose_plan(project_id)
    if approved:
        await agent.decide_plan(project_id, plan.plan_id, "approve")
    return agent, store, bus, roster, repo, feedback, sessions, project_id


async def test_dependencies_are_respected_and_no_task_completes_twice() -> None:
    agent, _, bus, _, repo, feedback, _, project_id = await make_executing_agent()
    plan = await agent.plan_view(project_id)
    first, second = plan.tasks
    assert second.depends_on == ("T1",)

    first_tick = await agent.tick(project_id)
    assert first_tick.dispatched == (first.task_id,)
    assert first_tick.completed == (first.task_id,)
    mid = await agent.plan_view(project_id)
    assert mid.tasks[1].status == "pending"

    second_tick = await agent.tick(project_id)
    assert second_tick.dispatched == (second.task_id,)
    assert second_tick.completed == (second.task_id,)
    assert (await agent.project_view(project_id)).status == "reviewing"
    assert len(feedback.requests) == 2
    assert [req.task_id for req in feedback.requests] == [first.task_id, second.task_id]
    assert len(repo.integrated) == 2

    final = await agent.plan_view(project_id)
    assert [task.status for task in final.tasks] == ["done", "done"]
    assert all(task.completed_at is not None and task.attempt == 1 for task in final.tasks)
    more = await agent.tick(project_id)
    assert more.dispatched == ()
    assert (
        sum(e.type == "master.task.state_changed" and e.payload["to"] == "done" for e in bus.events)
        == 2
    )
    assert len(feedback.requests) == 2


async def test_tasks_with_overlapping_write_paths_are_serialised() -> None:
    payload = two_task_payload()
    tasks = payload["tasks"]
    assert isinstance(tasks, list)
    second = dict(tasks[1])
    second["depends_on"] = []
    second["write_paths"] = ["src/search/styles"]
    tasks[1] = second
    agent, _, _, _, repo, feedback, _, project_id = await make_executing_agent(
        plan_payload_value=payload
    )
    first_tick = await agent.tick(project_id)
    assert len(first_tick.dispatched) == 1
    second_tick = await agent.tick(project_id)
    assert len(second_tick.dispatched) == 1
    assert len(feedback.requests) == 2
    assert len(repo.integrated) == 2


async def test_retries_are_bounded_and_the_count_is_visible() -> None:
    agent, _, bus, roster, _, feedback, _, project_id = await make_executing_agent(
        plan_payload_value=plan_payload(),
        worker_results=[worker_result() for _ in range(4)],
        verdicts=["needs_changes", "needs_changes", "needs_changes", "needs_changes"],
    )
    for _ in range(6):
        result = await agent.tick(project_id)
        if result.blocked:
            break
    plan = await agent.plan_view(project_id)
    task = plan.tasks[0]
    assert task.status == "blocked"
    assert task.blocked_reason == "max_review_cycles"
    assert task.review_cycles == task.max_review_cycles == 3
    assert task.attempt == 4
    assert len(roster.assign_calls) == 4
    assert len(feedback.requests) == 4
    assert len(roster.released) == 4
    assert any(e.type == "master.project.escalated" for e in bus.events)
    assert sum(e.type == "master.task.dispatched" for e in bus.events) == 4


@pytest.mark.parametrize(
    ("spent_before", "cost", "expected_dispatched", "expected_status", "escalated"),
    [
        (Decimal("20"), Decimal("0"), 0, "paused", True),
        (Decimal("10"), Decimal("15"), 1, "paused", True),
        (Decimal("10"), Decimal("1"), 2, "reviewing", False),
    ],
    ids=["at-budget", "crossing-budget", "within-budget"],
)
async def test_budget_escalation_stops_dispatch(
    spent_before: Decimal,
    cost: Decimal,
    expected_dispatched: int,
    expected_status: str,
    escalated: bool,
) -> None:
    payload = two_task_payload()
    tasks = payload["tasks"]
    assert isinstance(tasks, list)
    second = dict(tasks[1])
    second["depends_on"] = []
    tasks[1] = second
    agent, store, bus, _, _, _, _, project_id = await make_executing_agent(
        plan_payload_value=payload,
        worker_results=[worker_result(cost_usd=cost), worker_result(cost_usd=cost)],
    )
    await store.add_spent(project_id, spent_before)
    results = [await agent.tick(project_id)]
    if not results[0].escalated and (await agent.project_view(project_id)).status == "executing":
        results.append(await agent.tick(project_id))
    total_dispatched = sum(len(result.dispatched) for result in results)
    assert total_dispatched == expected_dispatched
    assert any(result.escalated for result in results) is escalated
    assert (await agent.project_view(project_id)).status == expected_status
    if escalated:
        assert any(e.type == "master.project.escalated" for e in bus.events)
        assert any(
            e.type == "master.project.state_changed" and e.payload["to"] == "paused"
            for e in bus.events
        )
        assert (await agent.tick(project_id)).dispatched == ()


async def test_conflict_triggers_re_dispatch_and_second_conflict_blocks() -> None:
    agent, _, _, roster, repo, feedback, _, project_id = await make_executing_agent(
        plan_payload_value=plan_payload(),
        worker_results=[worker_result(), worker_result(), worker_result()],
        integrations=[
            IntegrationResult(status="conflicted", conflicts=("src/a.py",)),
            IntegrationResult(status="integrated", commit="c" * 40),
        ],
    )
    first = await agent.tick(project_id)
    assert first.retried and not first.completed
    plan = await agent.plan_view(project_id)
    assert plan.tasks[0].status == "ready"
    assert plan.tasks[0].conflict_count == 1
    assert plan.tasks[0].workspace_id is None

    second = await agent.tick(project_id)
    assert second.completed and not second.retried
    assert (await agent.project_view(project_id)).status == "reviewing"
    assert len(roster.assign_calls) == 2
    assert len(repo.integrated) == 2
    assert len(feedback.requests) == 2

    agent2, _, bus2, _, _, _, _, project2 = await make_executing_agent(
        plan_payload_value=plan_payload(),
        worker_results=[worker_result(), worker_result()],
        integrations=[
            IntegrationResult(status="conflicted", conflicts=("src/a.py",)),
            IntegrationResult(status="conflicted", conflicts=("src/a.py",)),
        ],
    )
    await agent2.tick(project2)
    blocked = await agent2.tick(project2)
    assert blocked.blocked
    task = (await agent2.plan_view(project2)).tasks[0]
    assert task.status == "blocked"
    assert task.blocked_reason == "merge_conflict"
    assert task.conflict_count == 2
    assert any(e.type == "master.project.escalated" for e in bus2.events)


async def test_workspace_creation_failure_after_conflict_blocks_and_escalates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent, _, bus, roster, repo, _, _, project_id = await make_executing_agent(
        plan_payload_value=plan_payload(),
        worker_results=[worker_result(), worker_result()],
        integrations=[
            IntegrationResult(status="conflicted", conflicts=("src/a.py",)),
            IntegrationResult(status="integrated", commit="c" * 40),
        ],
    )
    original = repo.create_workspace
    calls = 0

    async def fail_second(
        project: uuid.UUID, task_id: uuid.UUID, write_paths: list[str]
    ) -> Workspace:
        nonlocal calls
        calls += 1
        if calls > 1:
            raise ValueError("Task branch already exists")
        return await original(project, task_id, write_paths)

    monkeypatch.setattr(repo, "create_workspace", fail_second)
    first = await agent.tick(project_id)
    assert first.retried and not first.blocked

    second = await agent.tick(project_id)

    assert second.blocked == (first.retried[0],)
    assert second.escalated is True
    task = (await agent.plan_view(project_id)).tasks[0]
    assert task.status == "blocked"
    assert task.blocked_reason == "merge_conflict"
    assert task.conflict_count == 1
    assert len(roster.released) == 2
    assert any(e.type == "master.project.escalated" for e in bus.events)
