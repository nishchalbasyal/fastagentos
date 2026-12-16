"""M2.3 package installation integration tests."""

import hashlib
import json
import shutil
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from agentos.infrastructure.events import EventBus
from agentos.infrastructure.storage.postgres.engine import (
    create_engine,
    create_session_factory,
)
from agentos.infrastructure.storage.postgres.models import (
    AgentRow,
    AgentSkillRow,
    AgentVersionRow,
    PackageInstallationRow,
)
from agentos.pillars.multi_agent_manager.interface import TaskAssignmentContext

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _installer_api() -> ModuleType:
    return import_module("agentos.services.packages.installer")


class _Approval:
    async def approve_installation(self, package_id: str, version: str, digest_sha256: str) -> bool:
        return True


class _TaskContexts:
    def __init__(self, contexts: dict[UUID, TaskAssignmentContext]) -> None:
        self.contexts = contexts

    async def get_task_context(self, task_id: UUID) -> TaskAssignmentContext:
        return self.contexts[task_id]


async def test_reference_package_installs_and_records_installation(
    migrated_db_url: str, tmp_path: Path
) -> None:
    installer_api = _installer_api()
    engine = create_engine(migrated_db_url)
    session_factory = create_session_factory(engine)
    event_bus = EventBus(session_factory)
    recorder = installer_api.EventBusInstallationRecorder(event_bus)
    source = tmp_path / "frontend-developer"
    shutil.copytree(_REPO_ROOT / "agent_templates" / "frontend-developer", source)
    installer = installer_api.PackageInstaller(
        packages_root=tmp_path / "packages",
        agentos_version="0.1.0",
        approval_port=_Approval(),
        recorder=recorder,
    )
    try:
        installed = await installer.install(
            source,
            source="builtin",
            source_ref="agent_templates/frontend-developer",
        )
        async with session_factory() as session:
            rows = list((await session.scalars(select(PackageInstallationRow))).all())
        events = await event_bus.replay()
    finally:
        await engine.dispose()

    assert len(rows) == 1
    row = rows[0]
    assert row.id == UUID(str(installed.installation_id))
    assert row.package_id == "agentos/frontend-developer"
    assert row.version == "0.1.0"
    assert row.digest_sha256 == installed.digest_sha256
    assert row.source == "builtin"
    assert row.source_ref == "agent_templates/frontend-developer"
    assert row.installed_path == str(installed.installed_path)

    assert len(events) == 1
    event = events[0]
    assert event.type == "packages.installation.completed"
    assert event.actor == "packages"
    assert event.payload == {
        "installation_id": str(row.id),
        "package_id": row.package_id,
        "version": row.version,
        "digest_sha256": row.digest_sha256,
    }


@pytest.mark.asyncio
async def test_reference_package_install_records_install_and_registry(
    migrated_db_url: str, tmp_path: Path
) -> None:
    from agentos.infrastructure.storage.postgres.models import EventRow
    from agentos.services.packages.interface import PackageValidationError

    installer_api = _installer_api()
    catalog_api = import_module("agentos.services.packages.catalog")
    manager_api = import_module("agentos.pillars.multi_agent_manager.manager")
    repository_api = import_module("agentos.pillars.multi_agent_manager.repositories")
    engine = create_engine(migrated_db_url)
    session_factory = create_session_factory(engine)
    event_bus = EventBus(session_factory)
    subscription = event_bus.subscribe(
        types={"packages.installation.completed", "workforce.version.registered"}
    )
    source = tmp_path / "frontend-developer"
    shutil.copytree(_REPO_ROOT / "agent_templates" / "frontend-developer", source)
    packages_root = tmp_path / "packages"
    installer = installer_api.PackageInstaller(
        packages_root=packages_root,
        agentos_version="0.1.0",
        approval_port=_Approval(),
        recorder=installer_api.EventBusInstallationRecorder(event_bus),
    )
    try:
        installed = await installer.install(
            source,
            source="builtin",
            source_ref="agent_templates/frontend-developer",
        )
        install_event = await anext(subscription)
        manager = manager_api.MultiAgentManager(
            package_catalog=catalog_api.PackageCatalog(
                packages_root=packages_root,
                agentos_version="0.1.0",
                session_factory=session_factory,
            ),
            repository=repository_api.AgentRepository(event_bus=event_bus),
        )
        version_id = await manager.handle_installation_completed(install_event)
        registration_event = await anext(subscription)
        replayed_version_id = await manager.handle_installation_completed(install_event)

        async with session_factory() as session:
            installation = await session.get(PackageInstallationRow, installed.installation_id)
            agent = await session.scalar(
                select(AgentRow).where(AgentRow.slug == "frontend-developer")
            )
            version = await session.get(AgentVersionRow, version_id)
            skills = list((await session.scalars(select(AgentSkillRow))).all())
            events = list((await session.scalars(select(EventRow).order_by(EventRow.id))).all())

        agent_file = installed.installed_path / "agent.yaml"
        agent_file.chmod(0o644)
        agent_file.write_text(agent_file.read_text(encoding="utf-8") + "\n# tampered\n")
        with pytest.raises(PackageValidationError):
            await manager.handle_installation_completed(install_event)
    finally:
        subscription.close()
        await engine.dispose()

    assert replayed_version_id == version_id
    assert installation is not None
    assert installation.source == "builtin"
    assert installation.source_ref == "agent_templates/frontend-developer"
    assert agent is not None
    assert agent.slug == "frontend-developer"
    assert agent.role == "frontend-developer"
    assert agent.origin == "builtin"
    assert version is not None
    assert version.source == "builtin"
    assert version.package_installation_id == installed.installation_id
    assert version.instructions == (source / "instructions" / "system.md").read_text(
        encoding="utf-8"
    )
    assert len(skills) == 1
    skill = skills[0]
    skill_text = (source / "skills" / "accessible-ui-components" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    skill_body = skill_text.split("---", 2)[2].lstrip("\n")
    assert skill.name == "accessible-ui-components"
    assert skill.description == (
        "Checklist and patterns for building accessible React components "
        "(semantics, labels, keyboard, focus, contrast). Use when creating or "
        "changing interactive UI."
    )
    assert skill.content == skill_body
    expected_content_hash = hashlib.sha256(
        json.dumps(
            {
                "definition": version.definition,
                "instructions": version.instructions,
                "skills": [
                    {
                        "name": skill.name,
                        "content_sha256": hashlib.sha256(skill_body.encode("utf-8")).hexdigest(),
                    }
                ],
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    assert version.content_sha256 == expected_content_hash
    assert registration_event.type == "workforce.version.registered"
    assert registration_event.actor == "multi_agent_manager"
    assert len(events) == 2
    assert [event.type for event in events] == [
        "packages.installation.completed",
        "workforce.version.registered",
    ]


async def _reference_manager_stack(
    migrated_db_url: str,
    tmp_path: Path,
    *,
    task_context_provider: Any | None = None,
) -> tuple[Any, Any, EventBus, Any, Any, Path, Any]:
    installer_api = _installer_api()
    catalog_api = import_module("agentos.services.packages.catalog")
    manager_api = import_module("agentos.pillars.multi_agent_manager.manager")
    repository_api = import_module("agentos.pillars.multi_agent_manager.repositories")
    engine = create_engine(migrated_db_url)
    session_factory = create_session_factory(engine)
    event_bus = EventBus(session_factory)
    subscription = event_bus.subscribe(
        types={
            "packages.installation.completed",
            "workforce.version.registered",
            "workforce.agent.recruited",
        }
    )
    packages_root = tmp_path / "packages"
    manager = manager_api.MultiAgentManager(
        package_catalog=catalog_api.PackageCatalog(
            packages_root=packages_root,
            agentos_version="0.1.0",
            session_factory=session_factory,
        ),
        repository=repository_api.AgentRepository(event_bus=event_bus),
        task_context_provider=task_context_provider,
    )
    source = tmp_path / "frontend-developer"
    shutil.copytree(_REPO_ROOT / "agent_templates" / "frontend-developer", source)
    installer = installer_api.PackageInstaller(
        packages_root=packages_root,
        agentos_version="0.1.0",
        approval_port=_Approval(),
        recorder=installer_api.EventBusInstallationRecorder(event_bus),
    )
    return engine, session_factory, event_bus, manager, installer, source, subscription


@pytest.mark.asyncio
async def test_roster_reports_role_gap_then_matches_reference(
    migrated_db_url: str, tmp_path: Path
) -> None:
    from agentos.infrastructure.storage.postgres.models import AgentRow, AgentVersionRow
    from agentos.pillars.multi_agent_manager.interface import RoleRequirement

    (
        engine,
        session_factory,
        _event_bus,
        manager,
        installer,
        source,
        subscription,
    ) = await _reference_manager_stack(migrated_db_url, tmp_path)
    requirements = (
        RoleRequirement(role="frontend-developer", task_count=1),
        RoleRequirement(role="backend-developer", task_count=1),
    )
    try:
        before = await manager.propose_roster(requirements)
        await installer.install(
            source,
            source="builtin",
            source_ref="agent_templates/frontend-developer",
        )
        installation_event = await anext(subscription)
        version_id = await manager.handle_installation_completed(installation_event)
        after = await manager.propose_roster(requirements)
        async with session_factory() as session:
            version = await session.get(AgentVersionRow, version_id)
            agent = await session.scalar(
                select(AgentRow).where(AgentRow.slug == "frontend-developer")
            )
            assert version is not None
            assert agent is not None
            version.status = "disabled"
            agent.enabled = False
            await session.commit()
        disabled = await manager.propose_roster(requirements)
    finally:
        subscription.close()
        await engine.dispose()

    assert before.versions_by_role == {}
    assert before.gaps == ("frontend-developer", "backend-developer")
    assert after.versions_by_role == {"frontend-developer": version_id}
    assert disabled.versions_by_role == {}
    assert disabled.gaps == ("frontend-developer", "backend-developer")


@pytest.mark.asyncio
async def test_recruitment_persists_reference_specialist_instances(
    migrated_db_url: str, tmp_path: Path
) -> None:
    from decimal import Decimal

    from agentos.core.ids import new_id
    from agentos.infrastructure.storage.postgres.models import (
        AgentInstanceRow,
        EventRow,
        ProjectRow,
    )
    from agentos.pillars.multi_agent_manager.interface import ApprovedRoster

    (
        engine,
        session_factory,
        event_bus,
        manager,
        installer,
        source,
        subscription,
    ) = await _reference_manager_stack(migrated_db_url, tmp_path)
    try:
        await installer.install(
            source,
            source="builtin",
            source_ref="agent_templates/frontend-developer",
        )
        installation_event = await anext(subscription)
        version_id = await manager.handle_installation_completed(installation_event)
        project_id = new_id()
        async with session_factory() as session:
            session.add(
                ProjectRow(
                    id=project_id,
                    name="M2.3 recruitment test",
                    slug="m23-recruitment-test",
                    goal="Verify Specialist recruitment.",
                    repo_path=str(tmp_path),
                    base_branch="main",
                    budget_usd=Decimal("10"),
                    max_concurrency=2,
                )
            )
            await session.commit()

        instances = await manager.recruit(
            project_id,
            ApprovedRoster(
                versions_by_role={"frontend-developer": version_id},
                tasks_by_role={"frontend-developer": 5, "backend-developer": 1},
                project_max_concurrency=2,
            ),
        )
        events = await event_bus.replay()
        async with session_factory() as session:
            rows = list(
                (
                    await session.scalars(
                        select(AgentInstanceRow).where(AgentInstanceRow.project_id == project_id)
                    )
                ).all()
            )
            recruited_events = list(
                (
                    await session.scalars(
                        select(EventRow).where(EventRow.type == "workforce.agent.recruited")
                    )
                ).all()
            )
    finally:
        subscription.close()
        await engine.dispose()

    assert len(instances) == len(rows) == 2
    assert all(instance.status == "idle" for instance in instances)
    assert all(row.status == "idle" for row in rows)
    assert all(row.agent_version_id == version_id for row in rows)
    assert len(recruited_events) == 2
    assert len([event for event in events if event.type == "workforce.agent.recruited"]) == 2
    assert all(event.project_id == project_id for event in recruited_events)


@pytest.mark.asyncio
async def test_concurrent_assignments_do_not_exceed_limit_or_double_book(
    migrated_db_url: str, tmp_path: Path
) -> None:
    from asyncio import gather
    from decimal import Decimal

    from agentos.core.ids import new_id
    from agentos.infrastructure.storage.postgres.models import (
        AgentInstanceRow,
        EventRow,
        ProjectRow,
    )
    from agentos.pillars.multi_agent_manager.interface import ApprovedRoster

    project_id = new_id()
    task_ids = tuple(new_id() for _ in range(8))
    task_context_provider = _TaskContexts(
        {
            task_id: TaskAssignmentContext(
                project_id=project_id,
                task_id=task_id,
                role="frontend-developer",
                project_max_concurrency=2,
            )
            for task_id in task_ids
        }
    )
    (
        engine,
        session_factory,
        _event_bus,
        manager,
        installer,
        source,
        subscription,
    ) = await _reference_manager_stack(
        migrated_db_url, tmp_path, task_context_provider=task_context_provider
    )
    try:
        await installer.install(
            source,
            source="builtin",
            source_ref="agent_templates/frontend-developer",
        )
        installation_event = await anext(subscription)
        version_id = await manager.handle_installation_completed(installation_event)
        async with session_factory() as session:
            session.add(
                ProjectRow(
                    id=project_id,
                    name="M2.3 concurrent assignment test",
                    slug="m23-concurrent-assignment-test",
                    goal="Verify assignment locking.",
                    repo_path=str(tmp_path),
                    base_branch="main",
                    budget_usd=Decimal("10"),
                    max_concurrency=2,
                )
            )
            await session.commit()
        await manager.recruit(
            project_id,
            ApprovedRoster(
                versions_by_role={"frontend-developer": version_id},
                tasks_by_role={"frontend-developer": 2},
                project_max_concurrency=2,
            ),
        )

        assignments = await gather(*(manager.assign(task_id) for task_id in task_ids))
        async with session_factory() as session:
            working_rows = list(
                (
                    await session.scalars(
                        select(AgentInstanceRow).where(
                            AgentInstanceRow.project_id == project_id,
                            AgentInstanceRow.status == "working",
                        )
                    )
                ).all()
            )
            assignment_events = list(
                (
                    await session.scalars(
                        select(EventRow).where(EventRow.type == "workforce.agent.assigned")
                    )
                ).all()
            )
    finally:
        subscription.close()
        await engine.dispose()

    launched = [assignment for assignment in assignments if assignment.decision == "launch"]
    instance_ids = [assignment.agent_instance_id for assignment in launched]
    assert len(launched) == min(len(task_ids), 2)
    assert len(set(instance_ids)) == len(instance_ids)
    assert len(working_rows) == 2
    assert {row.id for row in working_rows} == set(instance_ids)
    assert len(assignment_events) == len(launched)
    assert len({event.task_id for event in assignment_events}) == len(assignment_events)
    assert len({event.agent_instance_id for event in assignment_events}) == len(assignment_events)


@pytest.mark.asyncio
async def test_one_task_per_instance_and_concurrency_limit(
    migrated_db_url: str, tmp_path: Path
) -> None:
    from decimal import Decimal

    from agentos.core.ids import new_id
    from agentos.infrastructure.storage.postgres.models import (
        AgentInstanceRow,
        EventRow,
        ProjectRow,
    )
    from agentos.pillars.multi_agent_manager.interface import ApprovedRoster

    project_id = new_id()
    first_task_id = new_id()
    second_task_id = new_id()
    task_context_provider = _TaskContexts(
        {
            task_id: TaskAssignmentContext(
                project_id=project_id,
                task_id=task_id,
                role="frontend-developer",
                project_max_concurrency=1,
            )
            for task_id in (first_task_id, second_task_id)
        }
    )
    (
        engine,
        session_factory,
        _event_bus,
        manager,
        installer,
        source,
        subscription,
    ) = await _reference_manager_stack(
        migrated_db_url, tmp_path, task_context_provider=task_context_provider
    )
    try:
        await installer.install(
            source,
            source="builtin",
            source_ref="agent_templates/frontend-developer",
        )
        installation_event = await anext(subscription)
        version_id = await manager.handle_installation_completed(installation_event)
        async with session_factory() as session:
            session.add(
                ProjectRow(
                    id=project_id,
                    name="M2.3 one Task assignment test",
                    slug="m23-one-task-assignment-test",
                    goal="Verify one Task per Specialist.",
                    repo_path=str(tmp_path),
                    base_branch="main",
                    budget_usd=Decimal("10"),
                    max_concurrency=1,
                )
            )
            await session.commit()
        await manager.recruit(
            project_id,
            ApprovedRoster(
                versions_by_role={"frontend-developer": version_id},
                tasks_by_role={"frontend-developer": 1},
                project_max_concurrency=1,
            ),
        )

        first = await manager.assign(first_task_id)
        queued = await manager.assign(second_task_id)
        assert first.agent_instance_id is not None
        await manager.release(first.agent_instance_id)
        retried = await manager.assign(second_task_id)
        async with session_factory() as session:
            instance = await session.get(AgentInstanceRow, first.agent_instance_id)
            assignment_events = list(
                (
                    await session.scalars(
                        select(EventRow)
                        .where(EventRow.type == "workforce.agent.assigned")
                        .order_by(EventRow.id)
                    )
                ).all()
            )
            release_events = list(
                (
                    await session.scalars(
                        select(EventRow).where(EventRow.type == "workforce.agent.released")
                    )
                ).all()
            )
    finally:
        subscription.close()
        await engine.dispose()

    assert first.decision == "launch"
    assert queued.decision == "queue"
    assert retried.decision == "launch"
    assert retried.agent_instance_id == first.agent_instance_id
    assert instance is not None and instance.status == "working"
    assert [event.task_id for event in assignment_events] == [first_task_id, second_task_id]
    assert {event.agent_instance_id for event in assignment_events} == {first.agent_instance_id}
    assert len(release_events) == 1


async def _assigned_reference_specialist(
    migrated_db_url: str,
    tmp_path: Path,
) -> tuple[Any, Any, Any, UUID, UUID, UUID, UUID, UUID]:
    from decimal import Decimal

    from agentos.core.ids import new_id
    from agentos.infrastructure.storage.postgres.models import ProjectRow
    from agentos.pillars.multi_agent_manager.interface import ApprovedRoster

    project_id = new_id()
    task_id = new_id()
    other_task_id = new_id()
    task_context_provider = _TaskContexts(
        {
            task_context.task_id: task_context
            for task_context in (
                TaskAssignmentContext(
                    project_id=project_id,
                    task_id=task_id,
                    role="frontend-developer",
                    title="Implement a button",
                    acceptance_criteria=("Keyboard accessible",),
                    write_paths=("src/button.tsx",),
                ),
                TaskAssignmentContext(
                    project_id=project_id,
                    task_id=other_task_id,
                    role="frontend-developer",
                    title="Unassigned Task",
                ),
            )
        }
    )
    (
        engine,
        session_factory,
        _event_bus,
        manager,
        installer,
        source,
        subscription,
    ) = await _reference_manager_stack(
        migrated_db_url, tmp_path, task_context_provider=task_context_provider
    )
    await installer.install(
        source,
        source="builtin",
        source_ref="agent_templates/frontend-developer",
    )
    installation_event = await anext(subscription)
    version_id = await manager.handle_installation_completed(installation_event)
    async with session_factory() as session:
        session.add(
            ProjectRow(
                id=project_id,
                name="M2.3 WorkerSpec test",
                slug=f"m23-worker-spec-{project_id.hex}",
                goal="Verify WorkerSpec and instance lifecycle.",
                repo_path=str(tmp_path),
                base_branch="main",
                budget_usd=Decimal("10"),
                max_concurrency=1,
            )
        )
        await session.commit()
    await manager.recruit(
        project_id,
        ApprovedRoster(
            versions_by_role={"frontend-developer": version_id},
            tasks_by_role={"frontend-developer": 1},
            project_max_concurrency=1,
        ),
    )
    assignment = await manager.assign(task_id)
    assert assignment.agent_instance_id is not None
    return (
        engine,
        session_factory,
        manager,
        version_id,
        project_id,
        task_id,
        other_task_id,
        assignment.agent_instance_id,
    )


@pytest.mark.asyncio
async def test_worker_spec_and_lifecycle_use_registered_reference_version(
    migrated_db_url: str, tmp_path: Path
) -> None:
    from agentos.infrastructure.storage.postgres.models import (
        AgentInstanceRow,
        EventRow,
    )

    (
        engine,
        session_factory,
        manager,
        version_id,
        project_id,
        task_id,
        other_task_id,
        instance_id,
    ) = await _assigned_reference_specialist(migrated_db_url, tmp_path)
    try:
        spec = await manager.worker_spec(instance_id, task_id)
        with pytest.raises(ValueError, match="not assigned to the requested Task"):
            await manager.worker_spec(instance_id, other_task_id)
        await manager.release(instance_id)
        await manager.retire(instance_id)
        async with session_factory() as session:
            instance = await session.get(AgentInstanceRow, instance_id)
            lifecycle_events = list(
                (
                    await session.scalars(
                        select(EventRow).where(
                            EventRow.project_id == project_id,
                            EventRow.type.in_(
                                {
                                    "workforce.agent.released",
                                    "workforce.agent.retired",
                                }
                            ),
                        )
                    )
                ).all()
            )
    finally:
        await engine.dispose()

    assert spec.agent_version_id == version_id
    assert spec.model == "default"
    assert "## Workflow: implement-ui-task" in spec.system_prompt
    assert "## Task\nTitle: Implement a button" in spec.system_prompt
    assert "- Keyboard accessible" in spec.system_prompt
    assert instance is not None and instance.status == "retired"
    assert {event.type for event in lifecycle_events} == {
        "workforce.agent.released",
        "workforce.agent.retired",
    }
    assert all(event.agent_instance_id == instance_id for event in lifecycle_events)


@pytest.mark.asyncio
async def test_release_and_retire_are_idempotent_and_emit_events(
    migrated_db_url: str, tmp_path: Path
) -> None:
    from agentos.infrastructure.storage.postgres.models import EventRow

    (
        engine,
        session_factory,
        manager,
        _version_id,
        project_id,
        _task_id,
        _other_task_id,
        instance_id,
    ) = await _assigned_reference_specialist(migrated_db_url, tmp_path)
    try:
        await manager.release(instance_id)
        await manager.release(instance_id)
        await manager.retire(instance_id)
        await manager.retire(instance_id)
        async with session_factory() as session:
            events = list(
                (
                    await session.scalars(
                        select(EventRow).where(
                            EventRow.project_id == project_id,
                            EventRow.type.in_(
                                {"workforce.agent.released", "workforce.agent.retired"}
                            ),
                        )
                    )
                ).all()
            )
    finally:
        await engine.dispose()

    assert [event.type for event in events].count("workforce.agent.released") == 1
    assert [event.type for event in events].count("workforce.agent.retired") == 1


@pytest.mark.asyncio
async def test_release_and_retire_events_are_persisted(
    migrated_db_url: str, tmp_path: Path
) -> None:
    from agentos.infrastructure.storage.postgres.models import EventRow

    (
        engine,
        session_factory,
        manager,
        _version_id,
        project_id,
        _task_id,
        _other_task_id,
        instance_id,
    ) = await _assigned_reference_specialist(migrated_db_url, tmp_path)
    try:
        await manager.release(instance_id)
        await manager.retire(instance_id)
        async with session_factory() as session:
            events = list(
                (
                    await session.scalars(
                        select(EventRow).where(
                            EventRow.project_id == project_id,
                            EventRow.agent_instance_id == instance_id,
                            EventRow.type.in_(
                                {"workforce.agent.released", "workforce.agent.retired"}
                            ),
                        )
                    )
                ).all()
            )
    finally:
        await engine.dispose()

    assert len(events) == 2
    assert {event.type for event in events} == {
        "workforce.agent.released",
        "workforce.agent.retired",
    }
