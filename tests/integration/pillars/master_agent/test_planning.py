"""Master Agent planning against PostgreSQL: stored Plans, Tasks, DAG and events."""

from collections import deque
from collections.abc import AsyncIterator
from collections.abc import AsyncIterator as EventIterator
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentos.infrastructure.events.bus import EventBus
from agentos.infrastructure.runtime import (
    AgentRuntime,
    FakeRuntime,
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
    RuntimeResult,
)
from agentos.infrastructure.storage.postgres.models import (
    EventRow,
    MilestoneRow,
    ProjectPlanRow,
    ProjectRow,
    TaskDependencyRow,
    TaskRow,
)
from agentos.pillars.master_agent.interface import ProjectRequest
from agentos.pillars.master_agent.postgres import PostgresProjectStore
from agentos.pillars.master_agent.service import MasterAgentService
from agentos.pillars.session_manager.manager import SessionManager
from tests.unit.pillars.master_agent.fakes import FakeRepo

_REPO_ROOT = Path(__file__).resolve().parents[4]
REQUEST = ProjectRequest(
    name="Recipe Box",
    goal="Save recipes and search by ingredient.",
    repo_path="/unused/recipe-box",
    base_branch="main",
    budget_usd=Decimal("20"),
)
PLAN = {
    "summary": "Recipe search",
    "milestones": [{"title": "Core", "description": "Search works"}],
    "tasks": [
        {
            "key": "T1",
            "title": "Build search",
            "description": None,
            "role": "frontend-developer",
            "required_capabilities": ["frontend", "react"],
            "acceptance_criteria": ["Searching shows matches"],
            "depends_on": [],
            "write_paths": ["src/search"],
            "suggested_workflow": "implement-ui-task",
            "reviewer_capability": "code-review",
            "estimated_cost_usd": 2.0,
            "priority": 60,
            "resources": {},
        },
        {
            "key": "T2",
            "title": "Style search",
            "description": None,
            "role": "frontend-developer",
            "required_capabilities": ["frontend", "css"],
            "acceptance_criteria": ["Matches are styled"],
            "depends_on": ["T1"],
            "write_paths": ["src/styles"],
            "suggested_workflow": None,
            "reviewer_capability": "code-review",
            "estimated_cost_usd": 1.0,
            "priority": 50,
            "resources": {},
        },
    ],
}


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


class _QueuedRuntime:
    def __init__(self, results: list[RuntimeResult]) -> None:
        self._results = deque(results)
        self.provider_id = "fake"
        self.runtime_id = "fake"
        template = FakeRuntime([RuntimeResult(status="completed")])
        self.capabilities: RuntimeCapabilities = template.capabilities

    async def run(self, request: RuntimeRequest) -> EventIterator[RuntimeEvent]:
        script = FakeRuntime([self._results.popleft()])
        async for event in script.run(request):
            yield event


@pytest.mark.integration
async def test_valid_plan_is_stored_with_tasks_and_dependency_graph(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    runtime: AgentRuntime = _QueuedRuntime(
        [
            RuntimeResult(status="completed", structured_output={"questions": []}),
            RuntimeResult(status="completed", structured_output=PLAN),
        ]
    )
    bus = EventBus(factory)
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
    )
    project_id = await agent.start_project(REQUEST)
    plan = await agent.propose_plan(project_id)

    assert plan.version == 1
    async with factory() as session:
        project = await session.get(ProjectRow, project_id)
        stored_plan = await session.get(ProjectPlanRow, plan.plan_id)
        milestones = list(await session.scalars(select(MilestoneRow)))
        tasks = list(await session.scalars(select(TaskRow).order_by(TaskRow.key)))
        dependencies = list(await session.scalars(select(TaskDependencyRow)))
        events = list(
            await session.scalars(
                select(EventRow).where(EventRow.project_id == project_id).order_by(EventRow.id)
            )
        )
    assert project is not None and project.status == "awaiting_plan_approval"
    assert stored_plan is not None and stored_plan.status == "proposed"
    assert [milestone.title for milestone in milestones] == ["Core"]
    assert [(task.key, task.status) for task in tasks] == [("T1", "pending"), ("T2", "pending")]
    assert len(dependencies) == 1
    assert dependencies[0].task_id == tasks[1].id
    assert dependencies[0].depends_on_task_id == tasks[0].id
    assert [event.type for event in events][-2:] == [
        "master.plan.proposed",
        "master.project.state_changed",
    ]


@pytest.mark.integration
def test_migration_0009_up_and_down(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), "0009")
    engine = create_engine(fresh_db_url)
    try:
        with engine.connect() as connection:
            names = set(inspect(connection).get_table_names())
        assert {"project_plans", "milestones", "tasks", "task_dependencies"} <= names
        command.downgrade(_config(fresh_db_url), "0008")
        with engine.connect() as connection:
            names = set(inspect(connection).get_table_names())
        assert not {"project_plans", "milestones", "tasks", "task_dependencies"} & names
    finally:
        engine.dispose()
