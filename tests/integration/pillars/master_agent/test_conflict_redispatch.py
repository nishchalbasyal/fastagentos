"""Real Repo Manager conflict: re-dispatch failure blocks and escalates, never raises."""

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentos.infrastructure.events import EventBus
from agentos.infrastructure.runtime import (
    FakeRuntime,
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
    RuntimeResult,
)
from agentos.infrastructure.storage.postgres.models import (
    AgentInstanceRow,
    AgentRow,
    AgentVersionRow,
    EventRow,
    TaskRow,
    WorkspaceRow,
)
from agentos.pillars.feedback_agent.interface import EvaluationRequest, EvaluationResult
from agentos.pillars.master_agent.interface import DiscoveryAnswer, ProjectRequest
from agentos.pillars.master_agent.postgres import PostgresProjectStore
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
from agentos.pillars.repo_manager.git import GitRunner
from agentos.pillars.repo_manager.manager import RepoManagerService
from agentos.pillars.repo_manager.postgres import PostgresRepoStore
from agentos.pillars.session_manager.manager import SessionManager
from tests.repo_manager_fixtures import fixture_git, hostile_repo
from tests.unit.pillars.master_agent.test_planning import plan_payload
from tests.unit.pillars.repo_manager.fakes import FakeApprovals

_REPO_ROOT = Path(__file__).resolve().parents[4]
_VERSION_ID = uuid.UUID("01890000-0000-7000-8000-000000000701")
_INSTANCE_ID = uuid.UUID("01890000-0000-7000-8000-000000000702")


def _single_task_plan() -> dict[str, object]:
    payload = plan_payload()
    tasks = payload["tasks"]
    assert isinstance(tasks, list)
    task = dict(tasks[0])
    task["write_paths"] = ["src/shared.py"]
    task["acceptance_criteria"] = ["Shared file is updated"]
    payload["tasks"] = [task]
    return payload


class _ConflictRuntime:
    """Uses FakeRuntime for every run; the worker leaves a change that conflicts on merge."""

    def __init__(self, workspaces_root: Path, repo_path: Path, conflict_worktree: Path) -> None:
        self.workspaces_root = workspaces_root
        self.repo_path = repo_path
        self.conflict_worktree = conflict_worktree
        self.provider_id = "fake"
        self.runtime_id = "fake"
        template = FakeRuntime([RuntimeResult(status="completed")])
        self.capabilities: RuntimeCapabilities = template.capabilities
        self.requests: list[RuntimeRequest] = []
        self.conflict_made = False
        self.worker_runs = 0

    def _result(self, request: RuntimeRequest) -> RuntimeResult:
        if "Before anyone plans or writes code" in request.system_prompt:
            return RuntimeResult(
                status="completed",
                structured_output={
                    "questions": [{"question": "Who uses it?", "rationale": "Scope."}]
                },
                cost_usd=Decimal("0.01"),
                turns=1,
            )
        if "Turn the Project goal and the user's answers into a small Plan" in (
            request.system_prompt
        ):
            return RuntimeResult(
                status="completed",
                structured_output=_single_task_plan(),
                cost_usd=Decimal("0.01"),
                turns=1,
            )
        self.worker_runs += 1
        worktrees = [path for path in self.workspaces_root.glob("*/*") if path.is_dir()]
        assert worktrees, "worker Session has no active Worktree"
        content = "from worker\n" if self.worker_runs == 1 else "from resolved\n"
        for worktree in worktrees:
            path = worktree / "src" / "shared.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        if not self.conflict_made:
            self.conflict_made = True
            refs = fixture_git(
                self.repo_path,
                "for-each-ref",
                "--format=%(refname:short)",
                "refs/heads/agentos/",
            ).decode()
            integration = next(line for line in refs.splitlines() if line.endswith("/integration"))
            fixture_git(
                self.repo_path,
                "worktree",
                "add",
                str(self.conflict_worktree),
                integration,
            )
            path = self.conflict_worktree / "src" / "shared.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("from integration\n", encoding="utf-8")
            fixture_git(self.conflict_worktree, "add", "--", "src/shared.py")
            fixture_git(self.conflict_worktree, "commit", "-m", "conflicting integration change")
            fixture_git(self.repo_path, "worktree", "remove", str(self.conflict_worktree))
        return RuntimeResult(
            status="completed", final_text="Done.", cost_usd=Decimal("0.01"), turns=1
        )

    async def run(self, request: RuntimeRequest) -> AsyncIterator[RuntimeEvent]:
        self.requests.append(request)
        script = FakeRuntime([self._result(request)])
        async for event in script.run(request):
            yield event


class _RosterManager:
    def __init__(self) -> None:
        self.released: list[uuid.UUID] = []

    async def propose_task_roster(self, plan: tuple[TaskRequirement, ...]) -> TaskRosterProposal:
        return TaskRosterProposal(
            entries=tuple(
                TaskRosterEntry(
                    task_id=item.task_id,
                    agent_version_id=_VERSION_ID,
                    role="frontend-developer",
                    capabilities=item.required_capabilities,
                    permissions={},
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
        return Assignment(
            task_id=task_id,
            agent_instance_id=_INSTANCE_ID,
            decision="launch",
            reason="launched",
        )

    async def worker_spec(self, instance_id: uuid.UUID, task_id: uuid.UUID) -> WorkerSpec:
        return WorkerSpec(
            agent_version_id=_VERSION_ID,
            system_prompt="Worker system prompt",
            skills=(),
            model="default",
            tools_requested=(),
            permissions_declared={},
            default_resources={},
        )

    async def release(self, instance_id: uuid.UUID) -> None:
        self.released.append(instance_id)


class _Feedback:
    async def evaluate(self, req: EvaluationRequest) -> EvaluationResult:
        return EvaluationResult.model_validate({"evaluation_id": uuid.uuid4(), "verdict": "pass"})


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


@pytest.mark.integration
async def test_real_repo_manager_conflict_redispatch_retries_with_new_workspace(
    fresh_db_url: str, tmp_path: Path
) -> None:
    command.upgrade(_config(fresh_db_url), "head")
    engine = create_async_engine(fresh_db_url)
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
    try:
        bus = EventBus(factory)
        repo_path = hostile_repo(tmp_path)
        repo_manager = RepoManagerService(
            git=GitRunner(),
            store=PostgresRepoStore(factory),
            bus=bus,
            workspaces_root=tmp_path / "workspaces",
            approvals=FakeApprovals(approved=True),
        )
        runtime = _ConflictRuntime(tmp_path / "workspaces", repo_path, tmp_path / "conflict-wt")
        roster = _RosterManager()
        agent = MasterAgentService(
            repo=repo_manager,
            sessions=SessionManager(runtime, factory, bus, tmp_path / "sessions"),
            store=PostgresProjectStore(factory),
            bus=bus,
            discovery_model="model",
            discovery_budget_usd=Decimal("0.5"),
            discovery_max_turns=4,
            discovery_timeout_s=30.0,
            planning_model="model",
            roster_manager=roster,
            repo_preparer=repo_manager,
            execution_repo=repo_manager,
            feedback=_Feedback(),
            worker_model="default",
            worker_budget_usd=Decimal("1.0"),
            worker_max_turns=4,
            worker_timeout_s=30.0,
        )
        request = ProjectRequest(
            name="Conflict Box",
            goal="Update the shared file.",
            repo_path=str(repo_path),
            base_branch="main",
            budget_usd=Decimal("20"),
        )
        project_id = await agent.start_project(request)
        async with factory() as session, session.begin():
            agent_id = uuid.uuid4()
            session.add(
                AgentRow(
                    id=agent_id,
                    slug="conflict-developer",
                    display_name="Conflict Developer",
                    role="frontend-developer",
                    origin="builtin",
                )
            )
            await session.flush()
            session.add(
                AgentVersionRow(
                    id=_VERSION_ID,
                    agent_id=agent_id,
                    version="1.0.0",
                    instructions="Work.",
                    definition={
                        "model": {"tier": "default"},
                        "tools": {"required": [], "optional": []},
                        "resources": {
                            "cpu": 1,
                            "memory_mb": 128,
                            "disk_mb": 128,
                            "timeout_s": 60,
                        },
                        "workflows": {"default": None},
                    },
                    permissions={},
                    capabilities=("frontend", "react"),
                    content_sha256="0" * 64,
                    source="builtin",
                )
            )
            await session.flush()
            session.add(
                AgentInstanceRow(
                    id=_INSTANCE_ID,
                    project_id=project_id,
                    agent_version_id=_VERSION_ID,
                    display_name="Conflict Developer #1",
                    status="idle",
                )
            )
        [question] = (await agent.project_view(project_id)).questions
        await agent.submit_answers(
            project_id,
            [DiscoveryAnswer(question_id=question.question_id, answer="Me")],
        )
        plan = await agent.propose_plan(project_id)
        await agent.decide_plan(project_id, plan.plan_id, "approve")
        task = (await agent.plan_view(project_id)).tasks[0]

        first = await agent.tick(project_id)

        assert first.retried == (task.task_id,)
        after_conflict = await agent.plan_view(project_id)
        assert after_conflict.tasks[0].status == "ready"
        assert after_conflict.tasks[0].conflict_count == 1
        assert after_conflict.tasks[0].workspace_id is None
        async with factory() as session:
            workspace = await session.scalar(select(WorkspaceRow))
            assert workspace is not None and workspace.status == "conflicted"

        second = await agent.tick(project_id)

        assert second.completed == (task.task_id,)
        assert second.blocked == ()
        assert second.escalated is False
        final = await agent.plan_view(project_id)
        assert final.tasks[0].status == "done"
        assert final.tasks[0].attempt == 2
        assert final.tasks[0].conflict_count == 1
        assert final.tasks[0].completed_at is not None
        final_view = await agent.project_view(project_id)
        assert final_view.status == "reviewing"
        assert roster.released == [_INSTANCE_ID, _INSTANCE_ID]
        assert len(runtime.requests) == 4  # discovery, planning and two worker Sessions
        integration = f"agentos/{final_view.slug}/integration"
        assert fixture_git(repo_path, "show", f"{integration}:src/shared.py") == b"from resolved\n"
        async with factory() as session:
            task_row = await session.get(TaskRow, task.task_id)
            workspace_rows = list(
                await session.scalars(
                    select(WorkspaceRow)
                    .where(WorkspaceRow.task_id == task.task_id)
                    .order_by(WorkspaceRow.created_at, WorkspaceRow.id)
                )
            )
            events = list(
                await session.scalars(
                    select(EventRow).where(EventRow.project_id == project_id).order_by(EventRow.id)
                )
            )
        assert task_row is not None and task_row.status == "done"
        assert task_row.attempt == 2
        assert len(workspace_rows) == 2
        short = task.task_id.hex[-12:]
        assert {row.branch for row in workspace_rows} == {
            f"agentos/{final_view.slug}/task-{short}",
            f"agentos/{final_view.slug}/task-{short}-2",
        }
        assert sorted(row.status for row in workspace_rows) == ["conflicted", "removed"]
        assert sum(event.type == "master.task.dispatched" for event in events) == 2
        assert (
            sum(
                event.type == "master.task.state_changed" and event.payload.get("to") == "done"
                for event in events
            )
            == 1
        )
        assert not any(event.type == "master.project.escalated" for event in events)
    finally:
        await engine.dispose()
