"""Master Agent discovery through its public interface, with fakes for the other Pillars."""

import uuid
from decimal import Decimal
from pathlib import Path

import pytest

from agentos.pillars.master_agent.interface import (
    AnswerRejectedError,
    DiscoveryAnswer,
    DiscoveryFailedError,
    DiscoveryStateError,
    ProjectNotFoundError,
    ProjectRequest,
    RepositoryNotReadyError,
)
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


def make_agent(
    script: list[SessionResult | Exception],
    repo: FakeRepo | None = None,
    bus: FakeBus | None = None,
) -> tuple[MasterAgentService, FakeSessions, FakeStore, FakeBus]:
    sessions = FakeSessions(script)
    store = FakeStore()
    bus = bus or FakeBus()
    agent = MasterAgentService(
        repo=repo or FakeRepo(),
        sessions=sessions,
        store=store,
        bus=bus,
        discovery_model="planner-model",
        discovery_budget_usd=Decimal("0.50"),
        discovery_max_turns=4,
        discovery_timeout_s=120.0,
    )
    return agent, sessions, store, bus


async def test_start_project_posts_clarifying_questions() -> None:
    agent, _, _, bus = make_agent([questions_result("Who will use it?", "Do you need accounts?")])

    project_id = await agent.start_project(REQUEST)

    view = await agent.project_view(project_id)
    assert view.status == "discovery"
    assert view.goal == REQUEST.goal
    assert [q.question for q in view.questions] == ["Who will use it?", "Do you need accounts?"]
    assert [q.ordinal for q in view.questions] == [1, 2]
    assert all(q.state == "open" for q in view.questions)
    assert bus.types() == [
        "master.project.state_changed",
        "master.project.state_changed",
        "master.discovery.questions_posted",
    ]
    assert [e.payload for e in bus.events[:2]] == [
        {"from": None, "to": "draft", "reason": "created"},
        {"from": "draft", "to": "discovery", "reason": "repository inspected and clean"},
    ]
    assert bus.events[2].payload["question_ids"] == [str(q.question_id) for q in view.questions]
    assert all(event.project_id == project_id for event in bus.events)


async def test_discovery_runs_as_a_master_session_with_the_goal_and_a_schema() -> None:
    agent, sessions, _, _ = make_agent([questions_result("Who will use it?")])

    project_id = await agent.start_project(REQUEST)

    [spec] = sessions.specs
    assert spec.role == "master"
    assert spec.project_id == project_id
    assert spec.task_id is None and spec.workspace_id is None
    assert REQUEST.goal in spec.prompt
    assert spec.output_schema is not None
    assert spec.model == "planner-model"
    assert spec.budget_usd == Decimal("0.50")


async def test_slug_is_branch_safe_and_unique_per_project() -> None:
    agent, _, _, _ = make_agent([questions_result("Q?"), questions_result("Q?")])

    first = await agent.project_view(await agent.start_project(REQUEST))
    second = await agent.project_view(
        await agent.start_project(REQUEST.model_copy(update={"name": "  Ünïcode / Name!! "}))
    )

    assert first.slug.startswith("recipe-box-")
    assert first.slug != second.slug
    for slug in (first.slug, second.slug):
        assert slug.replace("-", "").isalnum() and slug == slug.lower() and slug.isascii()
    assert Path(first.repo_path) == Path(REQUEST.repo_path)


@pytest.mark.parametrize("bad", ["relative/path", ""])
def test_request_needs_an_absolute_repo_path(bad: str) -> None:
    with pytest.raises(ValueError):
        ProjectRequest.model_validate({**REQUEST.model_dump(), "repo_path": bad})


async def test_answers_and_skips_in_any_order_then_planning() -> None:
    agent, _, _, bus = make_agent([questions_result("Q1?", "Q2?", "Q3?")])
    project_id = await agent.start_project(REQUEST)
    q1, q2, q3 = (await agent.project_view(project_id)).questions

    view = await agent.submit_answers(
        project_id, [DiscoveryAnswer(question_id=q3.question_id, answer="Only me")]
    )
    assert view.status == "discovery"
    view = await agent.submit_answers(
        project_id,
        [
            DiscoveryAnswer(question_id=q1.question_id, skip=True),
            DiscoveryAnswer(question_id=q2.question_id, answer="No accounts"),
        ],
    )

    assert view.status == "planning"
    states = {q.question: (q.state, q.answer) for q in view.questions}
    assert states == {
        "Q1?": ("skipped", None),
        "Q2?": ("answered", "No accounts"),
        "Q3?": ("answered", "Only me"),
    }
    skipped = view.questions[0]
    assert skipped.skipped_at is not None and skipped.answered_at is None
    assert bus.events[-1].type == "master.project.state_changed"
    assert bus.events[-1].payload == {
        "from": "discovery",
        "to": "planning",
        "reason": "all questions answered or skipped",
    }


async def test_an_answer_can_replace_a_skip_while_in_discovery() -> None:
    agent, _, _, _ = make_agent([questions_result("Q1?", "Q2?")])
    project_id = await agent.start_project(REQUEST)
    q1, _ = (await agent.project_view(project_id)).questions

    await agent.submit_answers(project_id, [DiscoveryAnswer(question_id=q1.question_id, skip=True)])
    view = await agent.submit_answers(
        project_id, [DiscoveryAnswer(question_id=q1.question_id, answer="Changed my mind")]
    )

    assert view.questions[0].state == "answered"
    assert view.questions[0].skipped_at is None
    assert view.status == "discovery"


async def test_answers_after_discovery_are_rejected() -> None:
    agent, _, _, bus = make_agent([questions_result("Q1?")])
    project_id = await agent.start_project(REQUEST)
    [q1] = (await agent.project_view(project_id)).questions
    await agent.submit_answers(project_id, [DiscoveryAnswer(question_id=q1.question_id, skip=True)])
    events_before = len(bus.events)

    with pytest.raises(AnswerRejectedError):
        await agent.submit_answers(
            project_id, [DiscoveryAnswer(question_id=q1.question_id, answer="late")]
        )
    assert len(bus.events) == events_before


async def test_unknown_or_repeated_question_ids_are_rejected_without_changes() -> None:
    agent, _, _, _ = make_agent([questions_result("Q1?", "Q2?")])
    project_id = await agent.start_project(REQUEST)
    q1, _ = (await agent.project_view(project_id)).questions

    with pytest.raises(AnswerRejectedError):
        await agent.submit_answers(
            project_id,
            [
                DiscoveryAnswer(question_id=q1.question_id, answer="yes"),
                DiscoveryAnswer(question_id=uuid.uuid4(), answer="??"),
            ],
        )
    with pytest.raises(AnswerRejectedError):
        await agent.submit_answers(
            project_id,
            [
                DiscoveryAnswer(question_id=q1.question_id, answer="yes"),
                DiscoveryAnswer(question_id=q1.question_id, skip=True),
            ],
        )
    assert (await agent.project_view(project_id)).questions[0].state == "open"


@pytest.mark.parametrize(
    "values",
    [
        {"answer": "yes", "skip": True},
        {"answer": None, "skip": False},
        {"answer": "   ", "skip": False},
    ],
)
def test_an_answer_is_either_text_or_a_skip(values: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        DiscoveryAnswer.model_validate({"question_id": uuid.uuid4(), **values})


async def test_no_questions_moves_straight_to_planning() -> None:
    agent, _, _, bus = make_agent([questions_result()])

    view = await agent.project_view(await agent.start_project(REQUEST))

    assert view.status == "planning"
    assert view.questions == ()
    assert bus.types()[-2:] == ["master.discovery.questions_posted", "master.project.state_changed"]
    assert bus.events[-2].payload == {"question_ids": []}


async def test_dirty_repository_keeps_the_project_in_draft() -> None:
    repo = FakeRepo(dirty={"staged": [], "unstaged": ["app.py"], "untracked": ["new.txt"]})
    agent, sessions, _, bus = make_agent([], repo=repo)

    with pytest.raises(RepositoryNotReadyError) as raised:
        await agent.start_project(REQUEST)

    assert "2 uncommitted change(s)" in raised.value.reason
    view = await agent.project_view(raised.value.project_id)
    assert view.status == "draft"
    assert sessions.specs == []
    assert [event.payload["to"] for event in bus.events] == ["draft"]


async def test_failed_inspection_keeps_the_project_in_draft_without_leaking_the_message() -> None:
    agent, _, _, _ = make_agent([], repo=FakeRepo(error=RuntimeError("/secret/path not a repo")))

    with pytest.raises(RepositoryNotReadyError) as raised:
        await agent.start_project(REQUEST)

    assert raised.value.reason == "repository inspection failed: RuntimeError"
    assert (await agent.project_view(raised.value.project_id)).status == "draft"


async def test_invalid_output_is_retried_once_with_the_reason() -> None:
    bad = questions_result(structured_output={"questions": [{"question": "Q?"}]})
    agent, sessions, _, _ = make_agent([bad, questions_result("Who will use it?")])

    view = await agent.project_view(await agent.start_project(REQUEST))

    assert [q.question for q in view.questions] == ["Who will use it?"]
    assert len(sessions.specs) == 2
    assert "did not match the questions schema" in sessions.specs[1].prompt


@pytest.mark.parametrize(
    "first",
    [
        RuntimeError("provider down"),
        questions_result("Q?", status="failed"),
        questions_result("Same?", "same?"),
    ],
)
async def test_two_failed_attempts_leave_the_project_in_discovery(
    first: SessionResult | Exception,
) -> None:
    agent, sessions, _, bus = make_agent([first, questions_result(status="timed_out")])

    with pytest.raises(DiscoveryFailedError) as raised:
        await agent.start_project(REQUEST)

    assert raised.value.reason == "session timed_out"
    view = await agent.project_view(raised.value.project_id)
    assert view.status == "discovery"
    assert view.questions == ()
    assert "master.discovery.questions_posted" not in bus.types()
    assert len(sessions.specs) == 2


async def test_retry_discovery_after_a_failure() -> None:
    failed = questions_result(status="failed")
    agent, _, _, _ = make_agent([failed, failed, questions_result("Q1?")])
    with pytest.raises(DiscoveryFailedError) as raised:
        await agent.start_project(REQUEST)
    project_id = raised.value.project_id

    await agent.retry_discovery(project_id)

    view = await agent.project_view(project_id)
    assert [q.question for q in view.questions] == ["Q1?"]
    with pytest.raises(DiscoveryStateError):
        await agent.retry_discovery(project_id)


async def test_unknown_project_is_reported() -> None:
    agent, _, _, _ = make_agent([])

    with pytest.raises(ProjectNotFoundError):
        await agent.project_view(uuid.uuid4())
    with pytest.raises(ProjectNotFoundError):
        await agent.submit_answers(uuid.uuid4(), [])


async def test_retry_discovery_reinspects_a_draft_project_once_the_repo_is_clean() -> None:
    repo = FakeRepo(dirty={"staged": [], "unstaged": ["app.py"], "untracked": []})
    agent, _, _, bus = make_agent([questions_result("Q1?")], repo=repo)
    with pytest.raises(RepositoryNotReadyError) as raised:
        await agent.start_project(REQUEST)
    project_id = raised.value.project_id

    with pytest.raises(RepositoryNotReadyError):
        await agent.retry_discovery(project_id)
    repo.dirty = {"staged": [], "unstaged": [], "untracked": []}
    await agent.retry_discovery(project_id)

    view = await agent.project_view(project_id)
    assert view.status == "discovery"
    assert [q.question for q in view.questions] == ["Q1?"]
    assert [e.payload.get("to") for e in bus.events if "to" in e.payload] == ["draft", "discovery"]


async def test_discovery_failure_keeps_its_cause() -> None:
    cause = RuntimeError("provider down")
    agent, _, _, _ = make_agent([cause, cause])

    with pytest.raises(DiscoveryFailedError) as raised:
        await agent.start_project(REQUEST)

    assert raised.value.__cause__ is cause


@pytest.mark.parametrize(
    "path", ["/home/me/repo", "C:\\Users\\me\\repo", "\\\\server\\share\\repo"]
)
def test_request_accepts_posix_and_windows_absolute_paths(path: str) -> None:
    assert ProjectRequest.model_validate({**REQUEST.model_dump(), "repo_path": path}).repo_path


@pytest.mark.parametrize("path", ["C:foo", "repo", "./repo"])
def test_request_rejects_relative_paths(path: str) -> None:
    with pytest.raises(ValueError):
        ProjectRequest.model_validate({**REQUEST.model_dump(), "repo_path": path})
