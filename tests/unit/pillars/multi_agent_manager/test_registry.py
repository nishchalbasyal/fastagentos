"""Tests for package-driven Agent version registration."""

from pathlib import Path
from uuid import UUID

import pytest
from pydantic import JsonValue

from agentos.infrastructure.events import Event
from agentos.pillars.multi_agent_manager.interface import (
    AgentDefinition,
    AgentInstanceRef,
    Assignment,
    RecruitmentRequest,
    ResourceRequest,
    RosterCandidate,
    RosterVersion,
    TaskAssignmentContext,
    VersionSource,
    WorkerSpecSource,
)
from agentos.pillars.multi_agent_manager.manager import MultiAgentManager
from agentos.services.packages.interface import ValidatedPackage

_INSTALLATION_ID = UUID("01890000-0000-7000-8000-000000000101")
_VERSION_ID = UUID("01890000-0000-7000-8000-000000000102")


def _skill_field(skill: dict[str, JsonValue], name: str) -> str:
    value = skill.get(name)
    if not isinstance(value, str):
        raise AssertionError(f"skill field {name!r} is not text")
    return value


class _Catalog:
    def __init__(self, package: ValidatedPackage) -> None:
        self.package = package
        self.installation_ids: list[UUID] = []

    async def load_installed(self, installation_id: UUID) -> ValidatedPackage:
        self.installation_ids.append(installation_id)
        return self.package


class _Repository:
    def __init__(self) -> None:
        self.registrations: dict[tuple[str, str], tuple[str, UUID]] = {}
        self.calls: list[tuple[AgentDefinition, VersionSource]] = []

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        import hashlib
        import json

        self.calls.append((definition, source))
        key = (definition.slug, definition.version)
        content_sha256 = hashlib.sha256(
            json.dumps(
                {
                    "definition": definition.definition,
                    "instructions": definition.instructions,
                    "skills": [
                        {
                            "name": _skill_field(skill, "name"),
                            "content_sha256": _skill_field(skill, "content_sha256"),
                        }
                        for skill in sorted(
                            definition.skills, key=lambda skill: _skill_field(skill, "name")
                        )
                    ],
                },
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()
        existing = self.registrations.get(key)
        if existing is not None:
            digest, version_id = existing
            if digest != content_sha256:
                from agentos.pillars.multi_agent_manager.repositories import (
                    AgentVersionConflict,
                )

                raise AgentVersionConflict("Agent version content is immutable")
            return version_id
        self.registrations[key] = (content_sha256, _VERSION_ID)
        return _VERSION_ID

    async def active_versions(self, roles: tuple[str, ...]) -> list[RosterVersion]:
        raise AssertionError("registry operations do not propose Rosters")

    async def recruit(
        self, project_id: UUID, requests: tuple[RecruitmentRequest, ...]
    ) -> list[AgentInstanceRef]:
        raise AssertionError("registry operations do not recruit Specialists")

    async def roster_candidates(self) -> list[RosterCandidate]:
        raise AssertionError("this test does not use capability recruitment")

    async def recruit_versions(
        self, project_id: UUID, requests: tuple[tuple[UUID, int], ...]
    ) -> list[AgentInstanceRef]:
        raise AssertionError("this test does not use capability recruitment")

    async def version_resources(
        self, agent_version_id: UUID
    ) -> tuple[UUID, dict[str, JsonValue]] | None:
        raise AssertionError("this test does not use capability recruitment")

    async def assignment_resources(self, role: str) -> tuple[UUID, dict[str, JsonValue]] | None:
        raise AssertionError("registry operations do not assign Tasks")

    async def assign(
        self,
        context: TaskAssignmentContext,
        request: ResourceRequest,
        agent_version_id: UUID,
        project_limit: int,
    ) -> Assignment:
        raise AssertionError("registry operations do not assign Tasks")

    async def release(self, instance_id: UUID) -> None:
        raise AssertionError("registry operations do not release Specialists")

    async def retire(self, instance_id: UUID) -> None:
        raise AssertionError("registry operations do not retire Specialists")

    async def worker_spec_source(
        self, instance_id: UUID, context: TaskAssignmentContext
    ) -> WorkerSpecSource:
        raise AssertionError("registry operations do not build WorkerSpecs")


def _package(
    *,
    instructions: str = "Follow the task specification.",
    skill_content: str = "Use accessible components.",
) -> ValidatedPackage:
    from hashlib import sha256

    skill_hash = sha256(skill_content.encode("utf-8")).hexdigest()
    return ValidatedPackage(
        path=Path("/unused"),
        digest_sha256="a" * 64,
        files=(),
        manifest={
            "id": "agentos/frontend-developer",
            "name": "Frontend Developer",
            "version": "0.1.0",
            "role": "frontend-developer",
            "description": "Builds web interfaces.",
        },
        agent={
            "apiVersion": "agentos/package/v1alpha1",
            "kind": "AgentDefinition",
            "role": "frontend-developer",
            "display_name": "Frontend Developer",
            "instructions": "instructions/system.md",
            "model": {"tier": "default"},
            "tools": {"required": ["Read"], "optional": []},
            "resources": {
                "cpu": 1,
                "memory_mb": 2048,
                "disk_mb": 5120,
                "gpu": "none",
                "timeout_s": 1800,
            },
            "limits": {"max_turns": 80, "default_budget_usd": 2.0},
            "skills": ["accessible-ui-components"],
            "workflows": {"default": "implement-ui-task"},
        },
        permissions={"filesystem": {"read": ["workspace"]}},
        workflows={},
        benchmarks={},
        instructions_body=instructions,
        skills=(
            {
                "name": "accessible-ui-components",
                "description": "Accessible component checklist.",
                "content": skill_content,
                "content_sha256": skill_hash,
            },
        ),
        installation_source="builtin",
        installation_source_ref="agent_templates/frontend-developer",
    )


def _event(installation_id: UUID = _INSTALLATION_ID) -> Event:
    return Event(
        type="packages.installation.completed",
        actor="packages",
        payload={
            "installation_id": str(installation_id),
            "package_id": "agentos/frontend-developer",
            "version": "0.1.0",
            "digest_sha256": "a" * 64,
        },
    )


def _manager(package: ValidatedPackage) -> tuple[MultiAgentManager, _Catalog, _Repository]:
    catalog = _Catalog(package)
    repository = _Repository()
    return MultiAgentManager(package_catalog=catalog, repository=repository), catalog, repository


@pytest.mark.asyncio
async def test_install_event_registers_agent_version_and_skills() -> None:
    manager, catalog, repository = _manager(_package())

    version_id = await manager.handle_installation_completed(_event())

    assert version_id == _VERSION_ID
    assert catalog.installation_ids == [_INSTALLATION_ID]
    assert len(repository.calls) == 1
    definition, source = repository.calls[0]
    assert definition.slug == "frontend-developer"
    assert definition.display_name == "Frontend Developer"
    assert definition.role == "frontend-developer"
    assert definition.instructions == "Follow the task specification."
    assert definition.skills == _package().skills
    assert definition.definition == _package().agent
    assert definition.permissions == _package().permissions
    assert source.source == "builtin"
    assert source.package_installation_id == _INSTALLATION_ID
    assert source.source_ref == "agent_templates/frontend-developer"


@pytest.mark.asyncio
async def test_replayed_install_event_is_idempotent() -> None:
    manager, _catalog, repository = _manager(_package())

    first = await manager.handle_installation_completed(_event())
    second = await manager.handle_installation_completed(_event())

    assert first == second == _VERSION_ID
    assert len(repository.registrations) == 1


@pytest.mark.asyncio
async def test_same_version_with_different_content_is_rejected() -> None:
    manager, catalog, _repository = _manager(_package())
    await manager.handle_installation_completed(_event())

    catalog.package = _package(instructions="Changed instructions.")

    from agentos.pillars.multi_agent_manager.repositories import AgentVersionConflict

    with pytest.raises(AgentVersionConflict):
        await manager.handle_installation_completed(_event())
