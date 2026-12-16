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

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _installer_api() -> ModuleType:
    return import_module("agentos.services.packages.installer")


class _Approval:
    async def approve_installation(self, package_id: str, version: str, digest_sha256: str) -> bool:
        return True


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
    migrated_db_url: str, tmp_path: Path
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
