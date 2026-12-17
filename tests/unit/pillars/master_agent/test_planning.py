"""Master Agent planning: proposal, code validation, bounded re-planning (ADR 0004)."""

import uuid
from decimal import Decimal

import pytest

from agentos.pillars.master_agent.interface import (
    DiscoveryAnswer,
    PlanDraft,
    PlanningFailedError,
    PlanStateError,
    ProjectRequest,
)
from agentos.pillars.master_agent.planning import build_planning_prompt, validate_plan
from agentos.pillars.master_agent.service import MasterAgentService
from agentos.pillars.session_manager.interface import SessionResult
from tests.unit.pillars.master_agent.fakes import (
    FakeBus,
    FakeRepo,
    FakeSessions,
    FakeStore,
    questions_result,
)

REQUEST = ProjectRequest(
    name="Recipe Box",
    goal="A web app where I save recipes and search them by ingredient.",
    repo_path="/home/me/recipe-box",
    base_branch="main",
    budget_usd=Decimal("20"),
)


def plan_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "summary": "Build the recipe search app.",
        "milestones": [
            {"title": "Core", "description": "Search works"},
        ],
        "tasks": [
            {
                "key": "T1",
                "title": "Build recipe search",
                "description": "Search recipes by ingredient.",
                "role": "frontend-developer",
                "required_capabilities": ["frontend", "react"],
                "acceptance_criteria": ["Searching by ingredient shows matching recipes"],
                "depends_on": [],
                "write_paths": ["src/search"],
                "suggested_workflow": "implement-ui-task",
                "reviewer_capability": "code-review",
                "estimated_cost_usd": 2.0,
                "priority": 60,
                "resources": {"cpu": 1, "memory_mb": 512, "disk_mb": 1024, "timeout_s": 600},
            }
        ],
    }
    payload.update(overrides)
    return payload


def plan_result(payload: dict[str, object] | None = None, **overrides: object) -> SessionResult:
    values: dict[str, object] = {
        "status": "completed",
        "cost_usd": Decimal("0.01"),
        "turns": 1,
        "structured_output": plan_payload() if payload is None else payload,
    }
    values.update(overrides)
    return SessionResult.model_validate(values)


def make_agent(
    script: list[SessionResult | Exception],
) -> tuple[MasterAgentService, FakeSessions, FakeStore, FakeBus]:
    sessions = FakeSessions(script)
    store = FakeStore()
    bus = FakeBus()
    agent = MasterAgentService(
        repo=FakeRepo(),
        sessions=sessions,
        store=store,
        bus=bus,
        discovery_model="planner-model",
        discovery_budget_usd=Decimal("0.50"),
        discovery_max_turns=4,
        discovery_timeout_s=120.0,
        planning_model="plan-model",
        planning_budget_usd=Decimal("1.00"),
        planning_max_turns=5,
        planning_timeout_s=120.0,
    )
    return agent, sessions, store, bus


async def planning_project(
    script: list[SessionResult | Exception],
) -> tuple[MasterAgentService, FakeSessions, FakeStore, FakeBus, uuid.UUID]:
    agent, sessions, store, bus = make_agent([questions_result("Who will use it?"), *script])
    project_id = await agent.start_project(REQUEST)
    [question] = (await agent.project_view(project_id)).questions
    await agent.submit_answers(
        project_id, [DiscoveryAnswer(question_id=question.question_id, answer="My family")]
    )
    return agent, sessions, store, bus, project_id


async def test_valid_plan_is_stored_with_tasks_dependencies_and_events() -> None:
    two_tasks = plan_payload()
    tasks = two_tasks["tasks"]
    assert isinstance(tasks, list)
    second = dict(tasks[0])
    second.update(
        {
            "key": "T2",
            "title": "Style the search page",
            "depends_on": ["T1"],
            "write_paths": ["src/styles"],
        }
    )
    two_tasks["tasks"] = [tasks[0], second]
    agent, sessions, _, bus, project_id = await planning_project([plan_result(two_tasks)])

    plan = await agent.propose_plan(project_id)

    assert plan.version == 1
    assert plan.status == "proposed"
    assert plan.budget_estimate_usd == Decimal("4.0")
    assert [task.key for task in plan.tasks] == ["T1", "T2"]
    assert plan.tasks[1].depends_on == ("T1",)
    assert plan.tasks[0].status == "pending"
    assert plan.tasks[0].required_capabilities == ("frontend", "react")
    assert plan.tasks[0].suggested_workflow == "implement-ui-task"
    assert plan.tasks[0].reviewer_capability == "code-review"
    assert (await agent.project_view(project_id)).status == "awaiting_plan_approval"
    assert bus.types()[-2:] == ["master.plan.proposed", "master.project.state_changed"]
    assert bus.events[-2].payload["plan_id"] == str(plan.plan_id)
    assert bus.events[-2].payload["version"] == 1
    assert bus.events[-1].payload == {
        "from": "planning",
        "to": "awaiting_plan_approval",
        "reason": "plan validated and proposed",
    }

    planning_spec = sessions.specs[-1]
    assert planning_spec.role == "master"
    assert planning_spec.model == "plan-model"
    assert "My family" in planning_spec.prompt
    assert "20" in planning_spec.prompt
    assert planning_spec.output_schema is not None


def test_plan_draft_and_validation_accept_the_valid_shape() -> None:
    draft = PlanDraft.model_validate(plan_payload())
    validation = validate_plan(draft, Decimal("20"))
    assert validation.valid
    assert validation.flagged_capabilities == ()


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"depends_on": ["T2"]}, "cycle"),
        ({"depends_on": ["T1"]}, "cannot depend on itself"),
        ({"depends_on": ["T9"]}, "unknown Task"),
        ({"estimated_cost_usd": 25.0}, "exceeds Project budget"),
        ({"write_paths": ["/etc/passwd"]}, "not allowed"),
        ({"write_paths": ["../secret"]}, "not allowed"),
        ({"write_paths": ["src/*.py"]}, "not allowed"),
    ],
)
def test_invalid_plan_proposals_are_rejected_with_a_reason(
    change: dict[str, object], expected: str
) -> None:
    payload = plan_payload()
    tasks = payload["tasks"]
    assert isinstance(tasks, list)
    first = dict(tasks[0])
    first.update(change)
    second = dict(first)
    second.update({"key": "T2", "depends_on": ["T1"], "write_paths": ["src/other"]})
    if change.get("depends_on") == ["T2"]:
        first["key"] = "T1"
        second.update({"key": "T2", "depends_on": ["T1"]})
        # T1 -> T2 -> T1 when the original task depends on T2.
        first["depends_on"] = ["T2"]
    payload["tasks"] = [first, second]
    draft = PlanDraft.model_validate(payload)
    validation = validate_plan(draft, Decimal("20"))
    assert not validation.valid
    assert any(expected in error for error in validation.errors)


def test_unknown_capabilities_are_flagged_not_dropped() -> None:
    payload = plan_payload()
    tasks = payload["tasks"]
    assert isinstance(tasks, list)
    task = dict(tasks[0])
    task["required_capabilities"] = ["frontend", "quantum-ux"]
    task["reviewer_capability"] = "mystery-review"
    payload["tasks"] = [task]
    draft = PlanDraft.model_validate(payload)
    validation = validate_plan(draft, Decimal("20"))
    assert validation.valid
    assert validation.flagged_capabilities == ("quantum-ux", "mystery-review")
    stored = validate_plan(draft, Decimal("20"))
    assert stored.flagged_capabilities == ("quantum-ux", "mystery-review")


async def test_invalid_plan_is_sent_back_once_with_reasons_and_recorded_as_events() -> None:
    bad = plan_payload()
    tasks = bad["tasks"]
    assert isinstance(tasks, list)
    task = dict(tasks[0])
    task["write_paths"] = ["/etc/passwd"]
    bad["tasks"] = [task]
    agent, sessions, _, bus, project_id = await planning_project([plan_result(bad), plan_result()])

    plan = await agent.propose_plan(project_id)

    assert plan.status == "proposed"
    assert len(sessions.specs) == 3  # discovery + two planning attempts
    assert "not allowed" in sessions.specs[2].prompt
    failures = [e for e in bus.events if e.type == "master.plan.validation_failed"]
    assert len(failures) == 1
    assert failures[0].payload["attempt"] == 1
    reasons_value = failures[0].payload["reasons"]
    assert isinstance(reasons_value, list)
    assert any(isinstance(reason, str) and "not allowed" in reason for reason in reasons_value)


async def test_replanning_is_bounded_and_final_failure_keeps_project_planning() -> None:
    bad = plan_payload()
    tasks = bad["tasks"]
    assert isinstance(tasks, list)
    task = dict(tasks[0])
    task["estimated_cost_usd"] = 100.0
    bad["tasks"] = [task]
    agent, sessions, _, bus, project_id = await planning_project(
        [plan_result(bad), plan_result(bad)]
    )

    with pytest.raises(PlanningFailedError) as raised:
        await agent.propose_plan(project_id)

    assert "exceeds Project budget" in " ".join(raised.value.reasons)
    assert (await agent.project_view(project_id)).status == "planning"
    assert len(sessions.specs) == 3  # discovery + exactly two planning attempts
    assert [e.type for e in bus.events].count("master.plan.validation_failed") == 2
    assert "master.plan.proposed" not in bus.types()


async def test_propose_plan_requires_planning_status() -> None:
    agent, _, _, _ = make_agent([questions_result("Q?")])
    project_id = await agent.start_project(REQUEST)
    with pytest.raises(PlanStateError):
        await agent.propose_plan(project_id)


def test_planning_prompt_includes_skipped_answers_and_retry_reason() -> None:
    prompt = build_planning_prompt(
        "Box", "Goal", [("Q1?", None, "skipped"), ("Q2?", "A", "answered")], Decimal("5"), "bad"
    )
    assert "Answer: skipped" in prompt
    assert "Answer: A" in prompt
    assert "bad" in prompt
