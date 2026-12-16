"""Feedback Agent against PostgreSQL: storage, events, replay and end-to-end verdicts."""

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
from agentos.infrastructure.storage.postgres.models import (
    AgentRow,
    AgentVersionRow,
    EvaluationRow,
    EventRow,
    ProjectRow,
    RepositoryRow,
    WorkspaceRow,
)
from agentos.pillars.feedback_agent.agent import FeedbackAgentService
from agentos.pillars.feedback_agent.interface import (
    CheckRequest,
    EvaluationConflictError,
    EvaluationRequest,
)
from agentos.pillars.feedback_agent.postgres import PostgresEvaluationStore
from agentos.pillars.session_manager.interface import SessionResult
from tests.unit.pillars.feedback_agent.fakes import FakeRepo, FakeSessions, review_result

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
