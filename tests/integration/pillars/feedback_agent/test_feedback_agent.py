"""Feedback Agent against PostgreSQL: storage, events, replay and end-to-end verdicts."""

import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentos.infrastructure.checks import CheckRun, CheckStep, FakeCheckRunner
from agentos.infrastructure.events.bus import EventBus, EventTransaction
from agentos.infrastructure.events.model import Event, StoredEvent
from agentos.infrastructure.runtime import FakeRuntime, RuntimeResult
from agentos.infrastructure.storage.postgres.models import (
    AgentRow,
    AgentVersionRow,
    EvaluationRow,
    EventRow,
    HumanFeedbackRow,
    ProjectRow,
    RepositoryRow,
    SessionRow,
    WorkspaceRow,
)
from agentos.pillars.feedback_agent.agent import FeedbackAgentService
from agentos.pillars.feedback_agent.interface import (
    CheckRequest,
    EvaluationConflictError,
    EvaluationRequest,
    HumanFeedbackInput,
)
from agentos.pillars.feedback_agent.postgres import PostgresEvaluationStore
from agentos.pillars.repo_manager.git import GitRunner
from agentos.pillars.repo_manager.manager import RepoManagerService
from agentos.pillars.repo_manager.postgres import PostgresRepoStore
from agentos.pillars.session_manager.interface import SessionResult
from agentos.pillars.session_manager.manager import SessionManager
from tests.repo_manager_fixtures import fixture_git, hostile_repo
from tests.unit.pillars.feedback_agent.fakes import FakeRepo, FakeSessions, review_result
from tests.unit.pillars.repo_manager.fakes import FakeApprovals

_REPO_ROOT = Path(__file__).resolve().parents[4]
CRITERIA = ("prints a greeting",)
ACCEPT = review_result(
    structured_output={
        "criteria": [{"criterion": CRITERIA[0], "status": "met", "detail": "in the diff"}]
    }
)
PASSED = CheckRun(status="passed", exit_code=0, duration_ms=3, summary="ok")
CRASHED = CheckRun(status="crashed", exit_code=None, duration_ms=3, summary="died")


@dataclass(frozen=True)
class Seeded:
    factory: async_sessionmaker[AsyncSession]
    project_id: uuid.UUID
    workspace_id: uuid.UUID
    agent_version_id: uuid.UUID


@pytest.fixture
async def seeded(fresh_db_url: str) -> AsyncIterator[Seeded]:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = fresh_db_url
    command.upgrade(config, "head")
    engine = create_async_engine(fresh_db_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, repository_id, workspace_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    agent_id, version_id = uuid.uuid4(), uuid.uuid4()
    async with factory() as session, session.begin():
        session.add(
            ProjectRow(
                id=project_id,
                name="feedback",
                slug=f"feedback-{project_id.hex[:8]}",
                goal="evaluate",
                repo_path="/unused",
                base_branch="main",
                budget_usd=Decimal("5"),
                spent_usd=Decimal("0"),
            )
        )
        session.add(
            AgentRow(
                id=agent_id,
                slug="builder",
                display_name="Builder",
                role="builder",
                origin="builtin",
            )
        )
        await session.flush()
        session.add(
            RepositoryRow(
                id=repository_id,
                project_id=project_id,
                path="/unused",
                base_branch="main",
                base_commit="a" * 40,
                status="prepared",
            )
        )
        session.add(
            AgentVersionRow(
                id=version_id,
                agent_id=agent_id,
                version="1.0.0",
                instructions="build",
                definition={},
                permissions={},
                content_sha256="0" * 64,
                source="builtin",
            )
        )
        await session.flush()
        session.add(
            WorkspaceRow(
                id=workspace_id,
                repository_id=repository_id,
                path=f"/unused/{workspace_id}",
                branch="agentos/task",
                base_commit="a" * 40,
                write_paths=["src"],
                status="active",
            )
        )
    try:
        yield Seeded(factory, project_id, workspace_id, version_id)
    finally:
        await engine.dispose()


def make_request(seed: Seeded, task_id: uuid.UUID, commit: str = "b" * 40) -> EvaluationRequest:
    return EvaluationRequest(
        project_id=seed.project_id,
        task_id=task_id,
        workspace_id=seed.workspace_id,
        agent_version_id=seed.agent_version_id,
        evaluated_commit=commit,
        acceptance_criteria=CRITERIA,
        checks=(CheckRequest(name="tests", command="pytest"),),
        attempt=1,
    )


def make_agent(
    seed: Seeded,
    checks: list[CheckStep],
    reviews: list[SessionResult | Exception] | None = None,
    repo: FakeRepo | None = None,
) -> tuple[FeedbackAgentService, FakeCheckRunner, FakeSessions]:
    runner = FakeCheckRunner({"tests": checks})
    sessions = FakeSessions([ACCEPT] if reviews is None else reviews)
    agent = FeedbackAgentService(
        repo=repo or FakeRepo(),
        sessions=sessions,
        checks=runner,
        store=PostgresEvaluationStore(seed.factory),
        bus=EventBus(seed.factory),
        review_model="review-model",
        review_budget_usd=Decimal("0.50"),
        review_max_turns=4,
        review_timeout_s=60.0,
    )
    return agent, runner, sessions


async def event_types(seed: Seeded) -> list[str]:
    async with seed.factory() as session:
        rows = await session.scalars(select(EventRow.type).order_by(EventRow.id))
        return [t for t in rows if t.startswith("feedback.")]


async def evaluation_rows(seed: Seeded) -> list[EvaluationRow]:
    async with seed.factory() as session:
        return list(await session.scalars(select(EvaluationRow)))


async def test_evaluation_row_and_completed_event_commit_together(
    seeded: Seeded, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = EventTransaction.record

    async def fail_completed(transaction: EventTransaction, event: Event) -> StoredEvent:
        if event.type == "feedback.evaluation.completed":
            raise RuntimeError("event record failure")
        return await original(transaction, event)

    monkeypatch.setattr(EventTransaction, "record", fail_completed)
    agent, _, _ = make_agent(seeded, [PASSED])
    with pytest.raises(RuntimeError, match="event record failure"):
        await agent.evaluate(make_request(seeded, uuid.uuid4()))

    assert await evaluation_rows(seeded) == []
    assert await event_types(seeded) == ["feedback.evaluation.started"]

    monkeypatch.setattr(EventTransaction, "record", original)
    agent, _, _ = make_agent(seeded, [PASSED])
    result = await agent.evaluate(make_request(seeded, uuid.uuid4()))
    [row] = await evaluation_rows(seeded)
    assert (row.id, row.verdict) == (result.evaluation_id, "pass")
    assert (await event_types(seeded))[-1] == "feedback.evaluation.completed"


async def test_replay_returns_stored_and_conflicting_commit_is_refused(seeded: Seeded) -> None:
    task_id = uuid.uuid4()
    agent, runner, sessions = make_agent(seeded, [PASSED])
    first = await agent.evaluate(make_request(seeded, task_id))

    again = await agent.evaluate(make_request(seeded, task_id))
    assert again == first
    assert len(runner.calls) == 1
    assert len(sessions.specs) == 1

    with pytest.raises(EvaluationConflictError):
        await agent.evaluate(make_request(seeded, task_id, commit="c" * 40))
    assert len(await evaluation_rows(seeded)) == 1


async def test_error_evaluation_is_replaced_on_retry(seeded: Seeded) -> None:
    task_id = uuid.uuid4()
    agent, _, _ = make_agent(seeded, [CRASHED, CRASHED])
    broken = await agent.evaluate(make_request(seeded, task_id))
    assert broken.verdict == "error"

    agent, _, _ = make_agent(seeded, [PASSED])
    retried = await agent.evaluate(make_request(seeded, task_id))

    assert retried.verdict == "pass"
    assert retried.evaluation_id == broken.evaluation_id
    [row] = await evaluation_rows(seeded)
    assert row.verdict == "pass"


async def test_session_ids_record_the_review_session(seeded: Seeded) -> None:
    agent, _, sessions = make_agent(seeded, [PASSED])
    result = await agent.evaluate(make_request(seeded, uuid.uuid4()))

    [row] = await evaluation_rows(seeded)
    assert len(sessions.specs) == 1
    assert len(row.session_ids) == 1
    assert row.id == result.evaluation_id
    assert row.workspace_id == seeded.workspace_id
    assert row.check_results[0]["status"] == "passed"


# --- End to end: real Repo Manager, real Session Manager on FakeRuntime, scripted checks ---

FAILED = CheckRun(
    status="failed", exit_code=1, duration_ms=3, summary="1 failed", failed_tests=("t",)
)


@dataclass(frozen=True)
class EndToEnd:
    agent: FeedbackAgentService
    runner: FakeCheckRunner
    request: EvaluationRequest
    workspace_path: Path


async def new_project(seed: Seeded) -> uuid.UUID:
    project_id = uuid.uuid4()
    async with seed.factory() as session, session.begin():
        session.add(
            ProjectRow(
                id=project_id,
                name="e2e",
                slug=f"e2e-{project_id.hex[:8]}",
                goal="evaluate",
                repo_path="/unused",
                base_branch="main",
                budget_usd=Decimal("5"),
                spent_usd=Decimal("0"),
            )
        )
    return project_id


async def end_to_end(
    seed: Seeded, tmp_path: Path, changes: dict[str, str], checks: list[CheckStep]
) -> EndToEnd:
    project_id, task_id = await new_project(seed), uuid.uuid4()
    repo_manager = RepoManagerService(
        git=GitRunner(),
        store=PostgresRepoStore(seed.factory),
        bus=EventBus(seed.factory),
        workspaces_root=tmp_path / "workspaces",
        approvals=FakeApprovals(),
    )
    await repo_manager.prepare(project_id, hostile_repo(tmp_path), "main", "feedback")
    workspace = await repo_manager.create_workspace(project_id, task_id, ["src"])
    for relative, content in changes.items():
        (workspace.path / relative).write_text(content, encoding="utf-8")
    commit = await repo_manager.snapshot(workspace.id, "Specialist finished")
    assert commit is not None
    runtime = FakeRuntime(
        [RuntimeResult(status="completed", structured_output=ACCEPT.structured_output)]
    )
    runner = FakeCheckRunner({"tests": checks})
    agent = FeedbackAgentService(
        repo=repo_manager,
        sessions=SessionManager(
            runtime, seed.factory, EventBus(seed.factory), tmp_path / "sessions"
        ),
        checks=runner,
        store=PostgresEvaluationStore(seed.factory),
        bus=EventBus(seed.factory),
        review_model="review-model",
        review_budget_usd=Decimal("0.50"),
        review_max_turns=4,
        review_timeout_s=60.0,
    )
    request = EvaluationRequest(
        project_id=project_id,
        task_id=task_id,
        workspace_id=workspace.id,
        agent_version_id=seed.agent_version_id,
        evaluated_commit=commit,
        acceptance_criteria=CRITERIA,
        checks=(CheckRequest(name="tests", command="pytest"),),
        attempt=1,
    )
    return EndToEnd(agent, runner, request, workspace.path)


@pytest.mark.parametrize(
    ("changes", "checks", "verdict"),
    [
        ({"src/a.py": "print('hello')\n"}, [PASSED], "pass"),
        ({"src/a.py": "print('hello')\n", "a.txt": "outside\n"}, [PASSED], "fail"),
        ({"src/a.py": "print('hello')\n"}, [FAILED, FAILED], "needs_changes"),
        ({"src/a.py": "print('hello')\n"}, [CRASHED, CRASHED], "error"),
    ],
    ids=["pass", "fail-scope", "needs-changes", "error-check-crash"],
)
async def test_four_verdicts_end_to_end(
    seeded: Seeded,
    tmp_path: Path,
    changes: dict[str, str],
    checks: list[CheckStep],
    verdict: str,
) -> None:
    run = await end_to_end(seeded, tmp_path, changes, checks)
    result = await run.agent.evaluate(run.request)

    assert result.verdict == verdict
    view = await run.agent.evaluation_view(result.evaluation_id)
    assert view.verdict == verdict
    assert view.evaluated_commit == run.request.evaluated_commit
    if verdict == "fail":
        assert view.scope_violations == ("a.txt",)


async def test_flaky_test_is_rerun_once_end_to_end(seeded: Seeded, tmp_path: Path) -> None:
    run = await end_to_end(seeded, tmp_path, {"src/a.py": "print('hello')\n"}, [FAILED, PASSED])
    result = await run.agent.evaluate(run.request)

    assert result.verdict == "pass"
    assert result.flags == ("flaky",)
    assert run.runner.calls == [("run", "tests", ()), ("rerun_failed", "tests", ("t",))]


async def test_record_human_feedback_stores_and_emits(seeded: Seeded) -> None:
    agent, _, _ = make_agent(seeded, [PASSED])
    target = uuid.uuid4()
    await agent.record_human_feedback(
        HumanFeedbackInput(target_type="evaluation", target_id=target, rating=4, comment="good")
    )

    async with seeded.factory() as session:
        [row] = list(await session.scalars(select(HumanFeedbackRow)))
        event = await session.scalar(
            select(EventRow).where(EventRow.type == "feedback.human_feedback.recorded")
        )
    assert (row.target_type, row.target_id, row.rating, row.comment) == (
        "evaluation",
        target,
        4,
        "good",
    )
    assert event is not None
    assert event.actor == "feedback_agent"
    assert event.payload == {"target": {"type": "evaluation", "id": str(target)}, "rating": 4}


async def test_evaluation_view_returns_stored_evaluation(seeded: Seeded) -> None:
    agent, _, _ = make_agent(seeded, [PASSED])
    result = await agent.evaluate(make_request(seeded, uuid.uuid4()))

    view = await agent.evaluation_view(result.evaluation_id)
    assert (view.evaluation_id, view.verdict, view.findings) == (
        result.evaluation_id,
        result.verdict,
        result.findings,
    )
    assert view.check_results == result.check_results
    with pytest.raises(LookupError):
        await agent.evaluation_view(uuid.uuid4())


async def test_stored_evaluation_and_events_contain_no_secret_text(
    seeded: Seeded, tmp_path: Path
) -> None:
    secret = "sk-ant-api03-supersecretvalue"
    run = await end_to_end(seeded, tmp_path, {"src/a.py": f"KEY = '{secret}'\n"}, [PASSED])
    result = await run.agent.evaluate(run.request)

    assert result.verdict == "needs_changes"
    assert "forbidden_content" in result.flags
    async with seeded.factory() as session:
        evaluation = await session.get(EvaluationRow, result.evaluation_id)
        events = list(await session.scalars(select(EventRow)))
        review_sessions = list(
            await session.scalars(select(SessionRow).where(SessionRow.role == "feedback_review"))
        )
    assert evaluation is not None
    stored = json.dumps([evaluation.findings, evaluation.check_results, evaluation.scope_report])
    assert "supersecretvalue" not in stored
    assert all("supersecretvalue" not in json.dumps(event.payload) for event in events)
    assert review_sessions == []


async def test_evaluation_never_changes_the_workspace(seeded: Seeded, tmp_path: Path) -> None:
    run = await end_to_end(seeded, tmp_path, {"src/a.py": "print('hello')\n"}, [PASSED])
    head = fixture_git(run.workspace_path, "rev-parse", "HEAD")
    status = fixture_git(run.workspace_path, "status", "--porcelain")
    files = {
        p: p.read_bytes()
        for p in run.workspace_path.rglob("*")
        if p.is_file() and ".git" not in p.parts
    }

    assert (await run.agent.evaluate(run.request)).verdict == "pass"

    assert fixture_git(run.workspace_path, "rev-parse", "HEAD") == head
    assert fixture_git(run.workspace_path, "status", "--porcelain") == status
    assert {p: p.read_bytes() for p in files} == files


async def test_racing_evaluation_of_the_same_attempt_returns_the_stored_one(
    seeded: Seeded, monkeypatch: pytest.MonkeyPatch
) -> None:
    task_id = uuid.uuid4()
    first_agent, _, _ = make_agent(seeded, [PASSED])
    first = await first_agent.evaluate(make_request(seeded, task_id))

    # The second evaluation read the store before the first one saved.
    racing, _, _ = make_agent(seeded, [PASSED])

    async def nothing_stored(*args: object, **kwargs: object) -> None:
        monkeypatch.undo()
        return None

    monkeypatch.setattr(racing.store, "find", nothing_stored)
    second = await racing.evaluate(make_request(seeded, task_id))

    assert second == first
    [row] = await evaluation_rows(seeded)
    assert row.id == first.evaluation_id

    monkeypatch.setattr(racing.store, "find", nothing_stored)
    with pytest.raises(EvaluationConflictError):
        await racing.evaluate(make_request(seeded, task_id, commit="c" * 40))
