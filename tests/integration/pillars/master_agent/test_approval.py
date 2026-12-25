"""Approval gate against PostgreSQL: persisted edits, rejection and approval record."""

from collections import deque
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentos.infrastructure.events.bus import EventBus
from agentos.infrastructure.runtime import (
    FakeRuntime,
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
    RuntimeResult,
)
from agentos.infrastructure.storage.postgres.models import (
    EventRow,
    ProjectPlanRow,
    ProjectRow,
    TaskRow,
)
from agentos.pillars.master_agent.interface import (
    DiscoveryAnswer,
    ProjectRequest,
    TaskEdit,
)
from agentos.pillars.master_agent.postgres import PostgresProjectStore
from agentos.pillars.master_agent.service import MasterAgentService
from agentos.pillars.session_manager.manager import SessionManager
from tests.unit.pillars.master_agent.fakes import FakeRepo, questions_result
from tests.unit.pillars.master_agent.test_approval import (
    VERSION_A,
    VERSION_B,
    FakeRepoPreparer,
    FakeRosterManager,
    two_task_payload,
)
from tests.unit.pillars.master_agent.test_planning import plan_result

_REPO_ROOT = Path(__file__).resolve().parents[4]
REQUEST = ProjectRequest(
    name="Approval Box",
    goal="Build a searchable recipe box.",
    repo_path="/unused/recipe-box",
    base_branch="main",
    budget_usd=Decimal("20"),
)


class _QueuedRuntime:
    def __init__(self, results: list[RuntimeResult]) -> None:
        self._results = deque(results)
        self.provider_id = "fake"
        self.runtime_id = "fake"
        template = FakeRuntime([RuntimeResult(status="completed")])
        self.capabilities: RuntimeCapabilities = template.capabilities

    async def run(self, request: RuntimeRequest) -> AsyncIterator[RuntimeEvent]:
        script = FakeRuntime([self._results.popleft()])
        async for event in script.run(request):
            yield event


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


@pytest.mark.integration
async def test_edit_remove_reject_and_approve_are_persisted_with_events(
    fresh_db_url: str, tmp_path: Path
) -> None:
    command.upgrade(_config(fresh_db_url), "head")
    engine = create_async_engine(fresh_db_url)
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
    try:
        q = questions_result("Who will use it?")
        p = plan_result(two_task_payload())
        runtime = _QueuedRuntime(
            [
                RuntimeResult(
                    status="completed",
                    structured_output=q.structured_output,
                    cost_usd=Decimal("0.01"),
                    turns=1,
                ),
                RuntimeResult(
                    status="completed",
                    structured_output=p.structured_output,
                    cost_usd=Decimal("0.01"),
                    turns=1,
                ),
            ]
        )
        bus = EventBus(factory)
        roster = FakeRosterManager()
        preparer = FakeRepoPreparer()
        agent = MasterAgentService(
            repo=FakeRepo(),
            sessions=SessionManager(runtime, factory, bus, tmp_path / "sessions"),
            store=PostgresProjectStore(factory),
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
        plan = await agent.propose_plan(project_id)
        assert plan.roster is not None and plan.roster.roster_version == 1
        first, second = plan.tasks

        edited = await agent.edit_task(
            project_id, first.task_id, TaskEdit(title="Build recipe search UI", priority=70)
        )
        assert next(task for task in edited.tasks if task.task_id == first.task_id).priority == 70
        after_remove = await agent.remove_task(project_id, second.task_id)
        assert [task.key for task in after_remove.tasks] == ["T1"]
        after_reject = await agent.reject_specialist(project_id, first.task_id, VERSION_A)
        assert after_reject.roster is not None
        assert after_reject.roster.roster_version == 4
        entry = next(item for item in after_reject.roster.entries if item.task_id == first.task_id)
        assert entry.agent_version_id == VERSION_B

        record = await agent.decide_plan(project_id, plan.plan_id, "approve", "Go")

        assert record is not None
        assert (record.plan_id, record.plan_version, record.roster_version) == (
            plan.plan_id,
            1,
            4,
        )
        assert len(roster.recruited) == 1 and len(preparer.calls) == 1
        async with factory() as session:
            project = await session.get(ProjectRow, project_id)
            plan_row = await session.get(ProjectPlanRow, plan.plan_id)
            tasks = list(await session.scalars(select(TaskRow)))
            events = list(
                await session.scalars(
                    select(EventRow).where(EventRow.project_id == project_id).order_by(EventRow.id)
                )
            )
        assert project is not None and project.status == "executing"
        assert plan_row is not None and plan_row.status == "approved"
        assert plan_row.decided_at is not None and plan_row.decision_note == "Go"
        assert plan_row.roster is not None and plan_row.roster["roster_version"] == 4
        assert len(tasks) == 1 and tasks[0].title == "Build recipe search UI"
        types = [event.type for event in events]
        for expected in (
            "master.plan.task_edited",
            "master.plan.task_removed",
            "master.plan.specialist_rejected",
            "master.plan.decided",
            "master.project.state_changed",
        ):
            assert expected in types
        last = events[-1]
        assert last.type == "master.project.state_changed"
        assert last.payload["to"] == "executing"
    finally:
        await engine.dispose()
