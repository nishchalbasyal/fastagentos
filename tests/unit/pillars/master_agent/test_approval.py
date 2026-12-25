"""Plan, Workforce and budget approval gate (issue #65)."""

import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import JsonValue

from agentos.pillars.master_agent.interface import (
    ApprovalBlockedError,
    DiscoveryAnswer,
    PlanEditError,
    PlanStateError,
    ProjectRequest,
    TaskEdit,
)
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
from agentos.pillars.repo_manager.interface import RepositoryRef
from agentos.pillars.session_manager.interface import SessionResult
from tests.unit.pillars.master_agent.fakes import (
    FakeBus,
    FakeRepo,
    FakeSessions,
    FakeStore,
    questions_result,
)
from tests.unit.pillars.master_agent.test_planning import plan_payload, plan_result

REQUEST = ProjectRequest(
    name="Recipe Box",
    goal="Save and search recipes.",
    repo_path="/home/me/recipe-box",
    base_branch="main",
    budget_usd=Decimal("20"),
)
VERSION_A = uuid.UUID("01890000-0000-7000-8000-000000000501")
VERSION_B = uuid.UUID("01890000-0000-7000-8000-000000000502")
PERMISSIONS_A: dict[str, JsonValue] = {
    "filesystem": {"read": ["workspace"], "write": ["task_write_paths"]}
}
PERMISSIONS_B: dict[str, JsonValue] = {
    "filesystem": {"read": ["workspace"]},
    "shell": {"exec": False},
}


class FakeRosterManager:
    def __init__(
        self,
        candidates: list[tuple[uuid.UUID, tuple[str, ...], dict[str, JsonValue]]] | None = None,
    ) -> None:
        self.candidates = candidates or [
            (VERSION_A, ("frontend", "react"), PERMISSIONS_A),
            (VERSION_B, ("frontend", "react"), PERMISSIONS_B),
        ]
        self.recruited: list[ApprovedTaskRoster] = []

    async def propose_task_roster(self, plan: tuple[TaskRequirement, ...]) -> TaskRosterProposal:
        entries: list[TaskRosterEntry] = []
        gaps: list[str] = []
        for requirement in plan:
            chosen = None
            for version_id, capabilities, permissions in self.candidates:
                if version_id in requirement.excluded_agent_version_ids:
                    continue
                if set(requirement.required_capabilities) <= set(capabilities):
                    chosen = (version_id, capabilities, permissions)
                    break
            if chosen is None:
                for version_id, capabilities, permissions in self.candidates:
                    if version_id not in requirement.excluded_agent_version_ids:
                        chosen = (version_id, capabilities, permissions)
                        break
            if chosen is None:
                entries.append(
                    TaskRosterEntry(
                        task_id=requirement.task_id,
                        uncovered_capabilities=requirement.required_capabilities,
                    )
                )
                gaps.extend(requirement.required_capabilities)
                continue
            version_id, capabilities, permissions = chosen
            uncovered = tuple(
                cap for cap in requirement.required_capabilities if cap not in capabilities
            )
            gaps.extend(uncovered)
            entries.append(
                TaskRosterEntry(
                    task_id=requirement.task_id,
                    agent_version_id=version_id,
                    role="frontend-developer",
                    capabilities=capabilities,
                    uncovered_capabilities=uncovered,
                    permissions=permissions,
                )
            )
        return TaskRosterProposal(entries=tuple(entries), gaps=tuple(dict.fromkeys(gaps)))

    async def assign(self, task_id: uuid.UUID) -> Assignment:
        raise AssertionError("approval tests do not dispatch Tasks")

    async def worker_spec(self, instance_id: uuid.UUID, task_id: uuid.UUID) -> WorkerSpec:
        raise AssertionError("approval tests do not dispatch Tasks")

    async def release(self, instance_id: uuid.UUID) -> None:
        raise AssertionError("approval tests do not dispatch Tasks")

    async def recruit_task_roster(
        self, project_id: uuid.UUID, roster: ApprovedTaskRoster
    ) -> list[AgentInstanceRef]:
        self.recruited.append(roster)
        return [
            AgentInstanceRef(
                id=uuid.uuid4(),
                project_id=project_id,
                agent_version_id=entry.agent_version_id or VERSION_A,
                display_name="Frontend Developer",
                role="frontend-developer",
                status="idle",
            )
            for entry in roster.entries
        ]


class FakeRepoPreparer:
    def __init__(self) -> None:
        self.calls: list[tuple[uuid.UUID, Path, str, str]] = []

    async def prepare(
        self, project_id: uuid.UUID, repo_path: Path, base_branch: str, slug: str
    ) -> RepositoryRef:
        self.calls.append((project_id, repo_path, base_branch, slug))
        return RepositoryRef(
            id=uuid.uuid4(),
            project_id=project_id,
            path=repo_path,
            base_branch=base_branch,
            base_commit="a" * 40,
            integration_branch=f"agentos/{slug}/integration",
            status="prepared",
        )


def two_task_payload() -> dict[str, object]:
    payload = plan_payload()
    tasks = payload["tasks"]
    assert isinstance(tasks, list)
    second = dict(tasks[0])
    second.update(
        {
            "key": "T2",
            "title": "Style search",
            "depends_on": ["T1"],
            "write_paths": ["src/styles"],
            "required_capabilities": ["frontend"],
        }
    )
    payload["tasks"] = [tasks[0], second]
    return payload


async def make_ready(
    planning_script: list[SessionResult | Exception] | None = None,
    roster_manager: FakeRosterManager | None = None,
    repo_preparer: FakeRepoPreparer | None = None,
) -> tuple[MasterAgentService, FakeStore, FakeBus, FakeRosterManager, FakeRepoPreparer, uuid.UUID]:
    roster = roster_manager or FakeRosterManager()
    preparer = repo_preparer or FakeRepoPreparer()
    sessions = FakeSessions(
        [
            questions_result("Who will use it?"),
            *(planning_script or [plan_result(two_task_payload())]),
        ]
    )
    store = FakeStore()
    bus = FakeBus()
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
        repo_preparer=preparer,
    )
    project_id = await agent.start_project(REQUEST)
    [question] = (await agent.project_view(project_id)).questions
    await agent.submit_answers(
        project_id, [DiscoveryAnswer(question_id=question.question_id, answer="Me")]
    )
    await agent.propose_plan(project_id)
    return agent, store, bus, roster, preparer, project_id


async def test_no_task_is_dispatched_before_approval() -> None:
    agent, _, _, roster, preparer, project_id = await make_ready()

    result = await agent.tick(project_id)

    plan = await agent.plan_view(project_id)
    assert result.dispatched == ()
    assert plan.status == "proposed"
    assert all(task.status == "pending" for task in plan.tasks)
    assert roster.recruited == []
    assert preparer.calls == []


async def test_edit_task_is_validated_and_recorded_as_an_event() -> None:
    agent, _, bus, _, _, project_id = await make_ready()
    plan = await agent.plan_view(project_id)
    task = plan.tasks[0]

    updated = await agent.edit_task(
        project_id,
        task.task_id,
        TaskEdit(title="Search by ingredient and tag", priority=70),
    )

    edited = next(item for item in updated.tasks if item.task_id == task.task_id)
    assert edited.title == "Search by ingredient and tag"
    assert edited.priority == 70
    assert updated.roster is not None and updated.roster.roster_version == 2
    event = next(e for e in bus.events if e.type == "master.plan.task_edited")
    assert event.payload["task_id"] == str(task.task_id)
    assert set(event.payload["fields"]) == {"title", "priority"}  # type: ignore[arg-type]

    with pytest.raises(PlanEditError):
        await agent.edit_task(project_id, task.task_id, TaskEdit(write_paths=["../outside"]))
    with pytest.raises(PlanEditError):
        await agent.edit_task(project_id, task.task_id, TaskEdit(estimated_cost_usd=Decimal("100")))
    with pytest.raises(PlanEditError):
        await agent.edit_task(project_id, task.task_id, TaskEdit())
    assert sum(e.type == "master.plan.task_edited" for e in bus.events) == 1


async def test_remove_task_validates_dependants_and_records_event() -> None:
    agent, _, bus, _, _, project_id = await make_ready()
    plan = await agent.plan_view(project_id)
    first, second = plan.tasks

    with pytest.raises(PlanEditError):
        await agent.remove_task(project_id, first.task_id)
    remaining = await agent.remove_task(project_id, second.task_id)
    assert [task.key for task in remaining.tasks] == ["T1"]
    assert any(e.type == "master.plan.task_removed" for e in bus.events)
    with pytest.raises(PlanEditError):
        await agent.remove_task(project_id, first.task_id)


async def test_rejecting_a_specialist_reruns_recruitment_and_records_versions() -> None:
    agent, _, bus, roster, preparer, project_id = await make_ready()
    plan = await agent.plan_view(project_id)
    task = plan.tasks[0]
    assert plan.roster is not None
    assert plan.roster.entries[0].agent_version_id == VERSION_A
    assert plan.roster.entries[0].permissions == PERMISSIONS_A

    updated = await agent.reject_specialist(project_id, task.task_id, VERSION_A)

    assert updated.roster is not None
    assert updated.roster.roster_version == 2
    entry = next(item for item in updated.roster.entries if item.task_id == task.task_id)
    assert entry.agent_version_id == VERSION_B
    assert entry.permissions == PERMISSIONS_B
    assert updated.roster.rejected_by_task[str(task.task_id)] == (VERSION_A,)
    rejected_event = next(e for e in bus.events if e.type == "master.plan.specialist_rejected")
    assert rejected_event.payload["rejected_agent_version_id"] == str(VERSION_A)
    assert rejected_event.payload["replacement_agent_version_id"] == str(VERSION_B)
    assert roster.recruited == []

    record = await agent.decide_plan(project_id, updated.plan_id, "approve", "Looks good")

    assert record is not None
    assert record.plan_id == updated.plan_id
    assert record.plan_version == 1
    assert record.roster_version == 2
    assert record.budget_usd == Decimal("20")
    assert record.decision_note == "Looks good"
    approved_entries = {e.task_id: e.agent_version_id for e in record.roster.entries}
    assert approved_entries[task.task_id] == VERSION_B
    assert len(roster.recruited) == 1
    assert len(preparer.calls) == 1
    assert (await agent.project_view(project_id)).status == "executing"
    decided = next(e for e in bus.events if e.type == "master.plan.decided")
    assert decided.payload == {
        "plan_id": str(updated.plan_id),
        "version": 1,
        "decision": "approved",
        "roster_version": 2,
    }


async def test_approval_is_blocked_while_capability_gaps_exist() -> None:
    roster = FakeRosterManager(candidates=[(VERSION_A, ("frontend",), PERMISSIONS_A)])
    agent, _, _, roster, preparer, project_id = await make_ready(
        roster_manager=roster,
        planning_script=None,
    )
    plan = await agent.plan_view(project_id)
    assert plan.roster is not None and plan.roster.gaps == ("react",)

    with pytest.raises(ApprovalBlockedError) as raised:
        await agent.decide_plan(project_id, plan.plan_id, "approve")

    assert raised.value.gaps == ("react",)
    assert (await agent.project_view(project_id)).status == "awaiting_plan_approval"
    assert roster.recruited == []
    assert preparer.calls == []


async def test_rejecting_the_plan_returns_to_planning_and_replanning_makes_version_two() -> None:
    agent, _, bus, _, _, project_id = await make_ready(
        planning_script=[plan_result(two_task_payload()), plan_result(two_task_payload())]
    )
    plan = await agent.plan_view(project_id)

    assert await agent.decide_plan(project_id, plan.plan_id, "reject", "Not right") is None
    rejected = await agent.plan_view(project_id)
    assert rejected.status == "rejected"
    assert (await agent.project_view(project_id)).status == "planning"
    decided = next(e for e in bus.events if e.type == "master.plan.decided")
    assert decided.payload["decision"] == "rejected"

    second = await agent.propose_plan(project_id)
    assert second.version == 2
    assert second.status == "proposed"
    with pytest.raises(PlanStateError):
        await agent.decide_plan(project_id, plan.plan_id, "approve")
