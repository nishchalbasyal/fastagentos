"""All five Pillars together on real PostgreSQL and real git with FakeRuntime."""

import re
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentos.infrastructure.checks import FakeCheckRunner
from agentos.infrastructure.events import Event, EventBus
from agentos.infrastructure.runtime import (
    FakeRuntime,
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
    RuntimeResult,
)
from agentos.infrastructure.storage.postgres.models import (
    AgentInstanceRow,
    EvaluationRow,
    EventRow,
    ProjectRow,
    SessionRow,
)
from agentos.pillars.feedback_agent.agent import FeedbackAgentService
from agentos.pillars.feedback_agent.postgres import PostgresEvaluationStore
from agentos.pillars.master_agent.interface import DiscoveryAnswer, ProjectRequest
from agentos.pillars.master_agent.postgres import (
    PostgresProjectStore,
    PostgresTaskContextProvider,
)
from agentos.pillars.master_agent.service import MasterAgentService
from agentos.pillars.multi_agent_manager.manager import MultiAgentManager
from agentos.pillars.multi_agent_manager.repositories import AgentRepository
from agentos.pillars.repo_manager.git import GitRunner
from agentos.pillars.repo_manager.manager import RepoManagerService
from agentos.pillars.repo_manager.postgres import PostgresRepoStore
from agentos.pillars.session_manager.manager import SessionManager
from agentos.services.packages.catalog import PackageCatalog
from agentos.services.packages.installer import EventBusInstallationRecorder, PackageInstaller
from tests.repo_manager_fixtures import fixture_git, hostile_repo
from tests.unit.pillars.repo_manager.fakes import FakeApprovals

_REPO_ROOT = Path(__file__).resolve().parents[4]
_REQUEST = ProjectRequest(
    name="Recipe Box",
    goal="A web app where I save recipes and search them by ingredient.",
    repo_path="/unused/repo",
    base_branch="main",
    budget_usd=Decimal("20"),
)
_PLAN = {
    "summary": "Build the recipe search app.",
    "milestones": [{"title": "Core", "description": "Search works"}],
    "tasks": [
        {
            "key": "T1",
            "title": "Build recipe search",
            "description": "Add search by ingredient.",
            "role": "frontend-developer",
            "required_capabilities": ["frontend", "react"],
            "acceptance_criteria": ["Searching by ingredient shows matching recipes"],
            "depends_on": [],
            "write_paths": ["src/search"],
            "suggested_workflow": None,
            "reviewer_capability": "code-review",
            "estimated_cost_usd": 2.0,
            "priority": 60,
            "resources": {},
        },
        {
            "key": "T2",
            "title": "Style recipe search",
            "description": "Style the search results.",
            "role": "frontend-developer",
            "required_capabilities": ["frontend", "react"],
            "acceptance_criteria": ["Search results are styled"],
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


class _ScriptedFakeRuntime:
    """Routes each Session to a scripted FakeRuntime, standing in for the real model."""

    def __init__(self, workspaces_root: Path) -> None:
        self.workspaces_root = workspaces_root
        self.provider_id = "fake"
        self.runtime_id = "fake"
        template = FakeRuntime([RuntimeResult(status="completed")])
        self.capabilities: RuntimeCapabilities = template.capabilities
        self.requests: list[RuntimeRequest] = []
        self.fake_runs = 0

    def _result(self, request: RuntimeRequest) -> RuntimeResult:
        if "Before anyone plans or writes code" in request.system_prompt:
            return RuntimeResult(
                status="completed",
                structured_output={
                    "questions": [
                        {
                            "question": "Who will use it?",
                            "rationale": "Shapes the interface.",
                        }
                    ]
                },
                cost_usd=Decimal("0.05"),
                turns=1,
            )
        if "Turn the Project goal and the user's answers into a small Plan" in (
            request.system_prompt
        ):
            return RuntimeResult(
                status="completed",
                structured_output=_PLAN,
                cost_usd=Decimal("0.05"),
                turns=1,
            )
        properties = (
            request.output_schema.get("properties") if request.output_schema is not None else None
        )
        if isinstance(properties, dict) and "criteria" in properties:
            criteria = _criteria_from_review(request.prompt)
            return RuntimeResult(
                status="completed",
                structured_output={
                    "criteria": [
                        {"criterion": criterion, "status": "met", "detail": "In the diff."}
                        for criterion in criteria
                    ]
                },
                cost_usd=Decimal("0.05"),
                turns=1,
            )
        if request.prompt.startswith("Task T1:"):
            relative, content = "src/search/feature.py", "def search():\n    return []\n"
        elif request.prompt.startswith("Task T2:"):
            relative, content = "src/styles/feature.css", ".results { color: #333; }\n"
        else:
            raise AssertionError(f"unexpected Session prompt: {request.prompt[:80]!r}")
        worktrees = [path for path in self.workspaces_root.glob("*/*") if path.is_dir()]
        assert worktrees, "worker Session has no active Worktree"
        for worktree in worktrees:
            path = worktree / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return RuntimeResult(
            status="completed",
            final_text="Done.",
            cost_usd=Decimal("0.25"),
            turns=1,
        )

    async def run(self, request: RuntimeRequest) -> AsyncIterator[RuntimeEvent]:
        self.requests.append(request)
        script = FakeRuntime([self._result(request)])
        self.fake_runs += 1
        async for event in script.run(request):
            yield event


def _criteria_from_review(prompt: str) -> list[str]:
    lines = prompt.splitlines()
    criteria: list[str] = []
    collecting = False
    for line in lines:
        if line == "Acceptance criteria:":
            collecting = True
            continue
        if collecting:
            if not line:
                break
            match = re.match(r"^\d+\. (.+)$", line)
            if match:
                criteria.append(match.group(1))
    assert criteria, "review prompt had no acceptance criteria"
    return criteria


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


@pytest.mark.integration
async def test_description_to_plan_approval_tasks_evaluation_and_integration(
    fresh_db_url: str, tmp_path: Path
) -> None:
    command.upgrade(_config(fresh_db_url), "head")
    engine = create_async_engine(fresh_db_url)
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
    try:
        bus = EventBus(factory)
        packages_root = tmp_path / "packages"
        installer = PackageInstaller(
            packages_root=packages_root,
            agentos_version="0.1.0",
            approval_port=_Approval(),
            recorder=EventBusInstallationRecorder(bus),
        )
        installed = await installer.install(
            _REPO_ROOT / "agent_templates" / "frontend-developer-v1alpha2",
            source="builtin",
            source_ref="agent_templates/frontend-developer-v1alpha2",
        )
        workspace_provider = PostgresTaskContextProvider(factory)
        manager = MultiAgentManager(
            package_catalog=PackageCatalog(
                packages_root=packages_root,
                agentos_version="0.1.0",
                session_factory=factory,
            ),
            repository=AgentRepository(event_bus=bus),
            task_context_provider=workspace_provider,
        )
        version_id = await manager.handle_installation_completed(
            Event(
                type="packages.installation.completed",
                actor="packages",
                payload={
                    "installation_id": str(installed.installation_id),
                    "package_id": installed.package_id,
                    "version": installed.version,
                    "digest_sha256": installed.digest_sha256,
                },
            )
        )
        repo_path = hostile_repo(tmp_path)
        repo_manager = RepoManagerService(
            git=GitRunner(),
            store=PostgresRepoStore(factory),
            bus=bus,
            workspaces_root=tmp_path / "workspaces",
            approvals=FakeApprovals(approved=True),
        )
        runtime = _ScriptedFakeRuntime(tmp_path / "workspaces")
        sessions = SessionManager(runtime, factory, bus, tmp_path / "sessions")
        feedback = FeedbackAgentService(
            repo=repo_manager,
            sessions=sessions,
            checks=FakeCheckRunner({}),
            store=PostgresEvaluationStore(factory),
            bus=bus,
            review_model="review-model",
            review_budget_usd=Decimal("0.5"),
            review_max_turns=4,
            review_timeout_s=30.0,
        )
        agent = MasterAgentService(
            repo=repo_manager,
            sessions=sessions,
            store=PostgresProjectStore(factory),
            bus=bus,
            discovery_model="model",
            discovery_budget_usd=Decimal("0.5"),
            discovery_max_turns=4,
            discovery_timeout_s=30.0,
            planning_model="model",
            planning_budget_usd=Decimal("0.5"),
            planning_max_turns=4,
            planning_timeout_s=30.0,
            roster_manager=manager,
            repo_preparer=repo_manager,
            execution_repo=repo_manager,
            feedback=feedback,
            worker_model="default",
            worker_budget_usd=Decimal("2.0"),
            worker_max_turns=5,
            worker_timeout_s=30.0,
        )
        request = _REQUEST.model_copy(update={"repo_path": str(repo_path), "name": "Recipe Box"})
        project_id = await agent.start_project(request)
        view = await agent.project_view(project_id)
        [question] = view.questions
        await agent.submit_answers(
            project_id,
            [DiscoveryAnswer(question_id=question.question_id, answer="My family")],
        )
        assert (await agent.project_view(project_id)).status == "planning"

        plan = await agent.propose_plan(project_id)
        assert plan.status == "proposed"
        assert [task.key for task in plan.tasks] == ["T1", "T2"]
        assert plan.tasks[1].depends_on == ("T1",)
        assert plan.roster is not None and plan.roster.gaps == ()
        assert all(entry.agent_version_id == version_id for entry in plan.roster.entries)
        # Nothing runs before approval.
        before = await agent.tick(project_id)
        assert before.dispatched == ()

        approval = await agent.decide_plan(project_id, plan.plan_id, "approve", "Go")
        assert approval is not None
        assert approval.plan_version == 1 and approval.roster_version == 1
        assert (await agent.project_view(project_id)).status == "executing"

        results = []
        for _ in range(10):
            results.append(await agent.tick(project_id))
            if (await agent.project_view(project_id)).status != "executing":
                break
        final_view = await agent.project_view(project_id)
        assert final_view.status == "reviewing", results
        final_plan = await agent.plan_view(project_id)
        assert [task.status for task in final_plan.tasks] == ["done", "done"]
        assert all(task.attempt == 1 and task.review_cycles == 0 for task in final_plan.tasks)
        assert all(task.completed_at is not None for task in final_plan.tasks)
        assert final_view.spent_usd > 0 and final_view.spent_usd <= final_view.budget_usd

        integration_branch = f"agentos/{final_view.slug}/integration"
        assert b"def search" in fixture_git(
            repo_path, "show", f"{integration_branch}:src/search/feature.py"
        )
        assert b".results" in fixture_git(
            repo_path, "show", f"{integration_branch}:src/styles/feature.css"
        )

        async with factory() as session:
            project = await session.get(ProjectRow, project_id)
            events = list(
                await session.scalars(
                    select(EventRow).where(EventRow.project_id == project_id).order_by(EventRow.id)
                )
            )
            session_rows = list(
                await session.scalars(select(SessionRow).where(SessionRow.project_id == project_id))
            )
            evaluations = list(await session.scalars(select(EvaluationRow)))
            instances = list(
                await session.scalars(
                    select(AgentInstanceRow).where(AgentInstanceRow.project_id == project_id)
                )
            )
        assert project is not None and project.status == "reviewing"
        types = [event.type for event in events]
        for expected in (
            "master.discovery.questions_posted",
            "master.plan.proposed",
            "master.plan.decided",
            "master.task.dispatched",
            "master.task.state_changed",
            "master.project.state_changed",
            "feedback.evaluation.completed",
            "repo.workspace.integrated",
        ):
            assert expected in types
        assert sum(event.type == "master.task.dispatched" for event in events) == 2
        assert sum(event.type == "feedback.evaluation.completed" for event in events) == 2
        assert sum(event.type == "repo.workspace.integrated" for event in events) == 2
        done_events = [
            event
            for event in events
            if event.type == "master.task.state_changed" and event.payload.get("to") == "done"
        ]
        assert len(done_events) == 2
        assert len({event.task_id for event in done_events}) == 2
        dispatches = [event for event in events if event.type == "master.task.dispatched"]
        t1_done = next(
            event for event in done_events if event.task_id == final_plan.tasks[0].task_id
        )
        t2_dispatch = next(
            event for event in dispatches if event.task_id == final_plan.tasks[1].task_id
        )
        assert t1_done.id < t2_dispatch.id
        assert "session.started" in types and "session.completed" in types
        assert len(evaluations) == 2 and all(row.verdict == "pass" for row in evaluations)
        assert len(session_rows) == 6
        assert {row.role for row in session_rows} == {"master", "worker", "feedback_review"}
        assert all(row.status == "completed" for row in session_rows)
        assert len(instances) == 2 and all(row.status == "idle" for row in instances)
        assert len(runtime.requests) == 6
        assert runtime.fake_runs == 6
    finally:
        await engine.dispose()


class _Approval:
    async def approve_installation(self, package_id: str, version: str, digest_sha256: str) -> bool:
        return True
