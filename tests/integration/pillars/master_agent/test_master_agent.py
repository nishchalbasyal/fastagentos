"""Master Agent discovery against PostgreSQL, the real EventBus and SessionManager (FakeRuntime)."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentos.infrastructure.events.bus import EventBus, EventTransaction
from agentos.infrastructure.events.model import Event
from agentos.infrastructure.runtime import FakeRuntime, RuntimeResult
from agentos.infrastructure.storage.postgres.models import (
    DiscoveryQuestionRow,
    EventRow,
    ProjectRow,
    SessionRow,
)
from agentos.pillars.master_agent.interface import (
    AnswerRejectedError,
    DiscoveryAnswer,
    ProjectRequest,
)
from agentos.pillars.master_agent.postgres import PostgresProjectStore
from agentos.pillars.master_agent.service import STATE_CHANGED, MasterAgentService
from agentos.pillars.session_manager.manager import SessionManager
from tests.unit.pillars.master_agent.fakes import FakeRepo

_REPO_ROOT = Path(__file__).resolve().parents[4]
QUESTIONS = {
    "questions": [
        {"question": "Who will use it?", "rationale": "Shapes the screens."},
        {"question": "Do you need accounts?", "rationale": "Changes the data model."},
    ]
}
REQUEST = ProjectRequest(
    name="Recipe Box",
    goal="Save recipes and search them by ingredient.",
    repo_path="/unused/recipe-box",
    base_branch="main",
    budget_usd=Decimal("20"),
)


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


@pytest.fixture
async def factory(fresh_db_url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    command.upgrade(_config(fresh_db_url), "head")
    engine = create_async_engine(fresh_db_url)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


class _Tx:
    def __init__(self, tx: EventTransaction, bus: "_FailingStateEvents") -> None:
        self._tx = tx
        self._bus = bus

    @property
    def session(self) -> AsyncSession:
        return self._tx.session

    async def record(self, event: Event) -> object:
        if self._bus.fail and event.type == STATE_CHANGED:
            raise RuntimeError("event store unavailable")
        return await self._tx.record(event)


class _FailingStateEvents:
    """The real EventBus, except that state-change events fail once `fail` is set."""

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.fail = False

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[_Tx]:
        async with self.bus.transaction() as tx:
            yield _Tx(tx, self)


@dataclass
class _Rig:
    agent: MasterAgentService
    bus: _FailingStateEvents
    runtime: FakeRuntime


def _rig(factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> _Rig:
    runtime = FakeRuntime([RuntimeResult(status="completed", structured_output=QUESTIONS)])
    bus = _FailingStateEvents(EventBus(factory))
    agent = MasterAgentService(
        repo=FakeRepo(),
        sessions=SessionManager(runtime, factory, EventBus(factory), tmp_path / "sessions"),
        store=PostgresProjectStore(factory),
        bus=bus,
        discovery_model="planner-model",
        discovery_budget_usd=Decimal("0.50"),
        discovery_max_turns=4,
        discovery_timeout_s=60.0,
    )
    return _Rig(agent, bus, runtime)


async def _events(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID
) -> list[EventRow]:
    async with factory() as session:
        rows = await session.scalars(
            select(EventRow)
            .where(EventRow.project_id == project_id, EventRow.type.like("master.%"))
            .order_by(EventRow.id)
        )
        return list(rows)


@pytest.mark.integration
async def test_goal_to_answered_questions_is_persisted(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    rig = _rig(factory, tmp_path)

    project_id = await rig.agent.start_project(REQUEST)
    first, second = (await rig.agent.project_view(project_id)).questions
    await rig.agent.submit_answers(
        project_id, [DiscoveryAnswer(question_id=second.question_id, skip=True)]
    )
    view = await rig.agent.submit_answers(
        project_id, [DiscoveryAnswer(question_id=first.question_id, answer="Just me")]
    )

    assert view.status == "planning"
    async with factory() as session:
        project = await session.get(ProjectRow, project_id)
        assert project is not None and project.status == "planning"
        rows = list(
            await session.scalars(
                select(DiscoveryQuestionRow)
                .where(DiscoveryQuestionRow.project_id == project_id)
                .order_by(DiscoveryQuestionRow.ordinal)
            )
        )
        sessions = list(
            await session.scalars(select(SessionRow).where(SessionRow.project_id == project_id))
        )
    assert [(row.answer, row.skipped_at is not None) for row in rows] == [
        ("Just me", False),
        (None, True),
    ]
    assert rows[0].answered_at is not None
    assert [(s.role, s.status) for s in sessions] == [("master", "completed")]
    events = await _events(factory, project_id)
    assert [(e.type, e.payload.get("to")) for e in events] == [
        ("master.project.state_changed", "draft"),
        ("master.project.state_changed", "discovery"),
        ("master.discovery.questions_posted", None),
        ("master.project.state_changed", "planning"),
    ]
    assert events[2].session_id == sessions[0].id
    assert events[2].payload["question_ids"] == [str(first.question_id), str(second.question_id)]
    assert rig.runtime.requests[0].output_schema is not None


@pytest.mark.integration
async def test_transition_and_its_event_commit_together(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    rig = _rig(factory, tmp_path)
    project_id = await rig.agent.start_project(REQUEST)
    questions = (await rig.agent.project_view(project_id)).questions
    rig.bus.fail = True

    with pytest.raises(RuntimeError, match="event store unavailable"):
        await rig.agent.submit_answers(
            project_id,
            [DiscoveryAnswer(question_id=q.question_id, answer="yes") for q in questions],
        )

    view = await rig.agent.project_view(project_id)
    assert view.status == "discovery"
    assert all(q.state == "open" for q in view.questions)
    assert [e.payload.get("to") for e in await _events(factory, project_id)][-1] is None


@pytest.mark.integration
async def test_answers_for_another_projects_question_are_rejected(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    rig = _rig(factory, tmp_path)
    mine = await rig.agent.start_project(REQUEST)
    other = await rig.agent.start_project(REQUEST)
    foreign = (await rig.agent.project_view(other)).questions[0]

    with pytest.raises(AnswerRejectedError):
        await rig.agent.submit_answers(
            mine, [DiscoveryAnswer(question_id=foreign.question_id, answer="no")]
        )
    assert (await rig.agent.project_view(other)).questions[0].state == "open"


@pytest.mark.integration
async def test_discovery_question_constraints(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    rig = _rig(factory, tmp_path)
    project_id = await rig.agent.start_project(REQUEST)
    question_id = (await rig.agent.project_view(project_id)).questions[0].question_id
    bad_updates = [
        "answer = 'x', answered_at = now(), skipped_at = now()",
        "answer = 'x', answered_at = NULL",
        "answer = NULL, answered_at = now()",
        "ordinal = 0",
        "ordinal = 2",
    ]
    for update in bad_updates:
        async with factory() as session:
            with pytest.raises(IntegrityError):
                async with session.begin():
                    await session.execute(
                        text(f"UPDATE discovery_questions SET {update} WHERE id = :id"),
                        {"id": question_id},
                    )


@pytest.mark.integration
def test_migration_0008_up_and_down(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), "0008")
    engine = create_engine(fresh_db_url)
    try:
        with engine.connect() as connection:
            assert "discovery_questions" in inspect(connection).get_table_names()
        command.downgrade(_config(fresh_db_url), "0007")
        with engine.connect() as connection:
            assert "discovery_questions" not in inspect(connection).get_table_names()
    finally:
        engine.dispose()
