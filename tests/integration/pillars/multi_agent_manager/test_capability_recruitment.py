"""Capability-based recruitment with PostgreSQL and the real v1alpha2 package."""

import shutil
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine as sync_create_engine
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.infrastructure.events import Event, EventBus
from agentos.infrastructure.storage.postgres.engine import create_engine, create_session_factory
from agentos.infrastructure.storage.postgres.models import (
    AgentInstanceRow,
    AgentVersionRow,
    ProjectRow,
)
from agentos.pillars.multi_agent_manager.interface import (
    ApprovedTaskRoster,
    TaskAssignmentContext,
    TaskRequirement,
)
from agentos.pillars.multi_agent_manager.manager import MultiAgentManager
from agentos.pillars.multi_agent_manager.repositories import AgentRepository
from agentos.services.packages.catalog import PackageCatalog
from agentos.services.packages.installer import EventBusInstallationRecorder, PackageInstaller
from agentos.services.packages.interface import ValidatedPackage

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


class _Approval:
    async def approve_installation(self, package_id: str, version: str, digest_sha256: str) -> bool:
        return True


class _TaskContexts:
    def __init__(self, contexts: dict[uuid.UUID, TaskAssignmentContext]) -> None:
        self.contexts = contexts

    async def get_task_context(self, task_id: uuid.UUID) -> TaskAssignmentContext:
        return self.contexts[task_id]


@pytest.mark.integration
def test_migration_0010_backfills_v1alpha1_capabilities(fresh_db_url: str) -> None:
    command.upgrade(_config(fresh_db_url), "0009")
    engine = sync_create_engine(fresh_db_url)
    try:
        agent_id, version_id = uuid.uuid4(), uuid.uuid4()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO agents (id, slug, display_name, role, origin) "
                    "VALUES (:id, 'legacy-agent', 'Legacy', 'legacy-role', 'builtin')"
                ),
                {"id": agent_id},
            )
            connection.execute(
                text(
                    "INSERT INTO agent_versions (id, agent_id, version, instructions, "
                    "definition, permissions, content_sha256, source) "
                    "VALUES (:id, :agent, '1.0.0', 'x', '{}', '{}', :sha, 'builtin')"
                ),
                {"id": version_id, "agent": agent_id, "sha": "0" * 64},
            )
        command.upgrade(_config(fresh_db_url), "0010")
        with engine.connect() as connection:
            capabilities = connection.execute(
                text("SELECT capabilities FROM agent_versions WHERE id = :id"),
                {"id": version_id},
            ).scalar_one()
        assert capabilities == ["legacy-role"]
        command.downgrade(_config(fresh_db_url), "0009")
        with engine.connect() as connection:
            columns = {
                column["name"] for column in inspect(connection).get_columns("agent_versions")
            }
        assert "capabilities" not in columns
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_v1alpha2_package_is_recruited_by_capabilities_and_runs_without_default_workflow(
    migrated_db_url: str, tmp_path: Path
) -> None:
    engine = create_engine(migrated_db_url)
    factory: async_sessionmaker[AsyncSession] = create_session_factory(engine)
    bus = EventBus(factory)
    packages_root = tmp_path / "packages"
    source = tmp_path / "frontend-developer-v1alpha2"
    shutil.copytree(_REPO_ROOT / "agent_templates" / "frontend-developer-v1alpha2", source)
    installer = PackageInstaller(
        packages_root=packages_root,
        agentos_version="0.1.0",
        approval_port=_Approval(),
        recorder=EventBusInstallationRecorder(bus),
    )
    project_id, task_id = uuid.uuid4(), uuid.uuid4()
    task_contexts = _TaskContexts({})
    manager = MultiAgentManager(
        package_catalog=PackageCatalog(
            packages_root=packages_root,
            agentos_version="0.1.0",
            session_factory=factory,
        ),
        repository=AgentRepository(event_bus=bus),
        task_context_provider=task_contexts,
    )
    try:
        installed = await installer.install(
            source, source="builtin", source_ref="agent_templates/frontend-developer-v1alpha2"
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
        async with factory() as session, session.begin():
            session.add(
                ProjectRow(
                    id=project_id,
                    name="Recruit",
                    slug=f"recruit-{project_id.hex[:8]}",
                    goal="Build UI",
                    repo_path="/unused",
                    base_branch="main",
                    budget_usd=Decimal("10"),
                )
            )
        async with factory() as session:
            version = await session.get(AgentVersionRow, version_id)
        assert version is not None
        assert version.capabilities == ["frontend", "react", "typescript", "accessibility"]

        proposal = await manager.propose_task_roster(
            (
                TaskRequirement(
                    task_id=task_id,
                    required_capabilities=("frontend", "react"),
                    role="frontend-developer",
                ),
                TaskRequirement(
                    task_id=uuid.uuid4(),
                    required_capabilities=("frontend", "quantum-ux"),
                    role="frontend-developer",
                ),
            )
        )
        assert proposal.entries[0].agent_version_id == version_id
        assert proposal.entries[0].uncovered_capabilities == ()
        assert proposal.entries[1].agent_version_id == version_id
        assert proposal.entries[1].uncovered_capabilities == ("quantum-ux",)
        assert proposal.gaps == ("quantum-ux",)

        roster = ApprovedTaskRoster(entries=(proposal.entries[0],), project_max_concurrency=1)
        instances = await manager.recruit_task_roster(project_id, roster)
        assert len(instances) == 1
        task_contexts.contexts[task_id] = TaskAssignmentContext(
            project_id=project_id,
            task_id=task_id,
            role="frontend-developer",
            title="Build button",
            acceptance_criteria=("Keyboard accessible",),
            write_paths=("src/button.tsx",),
            required_capabilities=("frontend", "react"),
            approved_agent_version_id=version_id,
        )
        assignment = await manager.assign(task_id)
        assert assignment.decision == "launch"
        assert assignment.agent_instance_id is not None
        spec = await manager.worker_spec(assignment.agent_instance_id, task_id)
        assert spec.agent_version_id == version_id
        assert "## Workflow:" not in spec.system_prompt
        assert "## Task\nTitle: Build button" in spec.system_prompt

        async with factory() as session:
            row = await session.get(AgentInstanceRow, assignment.agent_instance_id)
            assert row is not None and row.status == "working"
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_package_manifest_capabilities_reach_validated_package(
    tmp_path: Path,
) -> None:
    # Sanity: the fixture template normalizes capabilities and leaves default workflow optional.
    from agentos.services.packages.validator import validate_package

    source = tmp_path / "package"
    shutil.copytree(_REPO_ROOT / "agent_templates" / "frontend-developer-v1alpha2", source)
    package: ValidatedPackage = validate_package(source, "0.1.0")
    assert package.manifest["capabilities"] == [
        "frontend",
        "react",
        "typescript",
        "accessibility",
    ]
    assert package.agent["workflows"] == {"default": None}
