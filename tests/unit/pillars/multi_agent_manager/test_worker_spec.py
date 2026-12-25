"""Tests for deterministic WorkerSpec assembly and instance lifecycle."""

import json
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import JsonValue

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

_PROJECT_ID = UUID("01890000-0000-7000-8000-000000000101")
_TASK_ID = UUID("01890000-0000-7000-8000-000000000102")
_INSTANCE_ID = UUID("01890000-0000-7000-8000-000000000103")
_VERSION_ID = UUID("01890000-0000-7000-8000-000000000001")
_INSTALLATION_ID = UUID("01890000-0000-7000-8000-000000000104")
_GOLDEN_PATH = (
    Path(__file__).resolve().parents[4]
    / "tests"
    / "golden"
    / "worker_spec"
    / "frontend-developer.json"
)
_SKILL = {
    "name": "accessible-ui-components",
    "description": "Accessibility guidance.",
    "content": "Use accessible components.",
    "content_sha256": "a" * 64,
}
_WORKFLOW = {
    "name": "implement-ui-task",
    "steps": [
        {"id": "understand", "instruction": "Read the task."},
        {"id": "implement", "instruction": "Make changes."},
    ],
}


def _definition() -> AgentDefinition:
    return AgentDefinition(
        slug="frontend-developer",
        display_name="Frontend Developer",
        role="frontend-developer",
        version="0.1.0",
        instructions="Follow the task specification.",
        definition={
            "model": {"tier": "default"},
            "tools": {"required": ["Read"], "optional": ["Edit"]},
            "resources": {
                "cpu": 1,
                "memory_mb": 2048,
                "disk_mb": 5120,
                "gpu": "none",
                "timeout_s": 1800,
            },
            "skills": ["accessible-ui-components"],
            "workflows": {"default": "implement-ui-task"},
        },
        permissions={"filesystem": {"read": ["workspace"]}},
        skills=(_SKILL,),
    )


class _TaskContextProvider:
    async def get_task_context(self, task_id: UUID) -> TaskAssignmentContext:
        assert task_id == _TASK_ID
        return TaskAssignmentContext(
            project_id=_PROJECT_ID,
            task_id=task_id,
            role="frontend-developer",
            title="Build button",
            acceptance_criteria=("Keyboard accessible",),
            write_paths=("src/button.tsx",),
        )


class _Catalog:
    def __init__(self) -> None:
        self.installation_ids: list[UUID] = []

    async def load_installed(self, installation_id: UUID) -> ValidatedPackage:
        self.installation_ids.append(installation_id)
        return ValidatedPackage(
            path=Path("/unused"),
            digest_sha256="b" * 64,
            files=(),
            manifest={"version": "0.1.0", "role": "frontend-developer"},
            agent=_definition().definition,
            permissions=_definition().permissions,
            workflows={"implement-ui-task": _WORKFLOW},
            benchmarks={},
            instructions_body=_definition().instructions,
            skills=(_SKILL,),
        )


class _Repository:
    def __init__(self) -> None:
        self.released: list[UUID] = []
        self.retired: list[UUID] = []

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        raise AssertionError("WorkerSpec operations do not register Agent versions")

    async def active_versions(self, roles: tuple[str, ...]) -> list[RosterVersion]:
        raise AssertionError("WorkerSpec operations do not propose Rosters")

    async def recruit(
        self, project_id: UUID, requests: tuple[RecruitmentRequest, ...]
    ) -> list[AgentInstanceRef]:
        raise AssertionError("WorkerSpec operations do not recruit Specialists")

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
        raise AssertionError("WorkerSpec operations do not assign Tasks")

    async def assign(
        self,
        context: TaskAssignmentContext,
        request: ResourceRequest,
        agent_version_id: UUID,
        project_limit: int,
    ) -> Assignment:
        raise AssertionError("WorkerSpec operations do not assign Tasks")

    async def worker_spec_source(
        self, instance_id: UUID, context: TaskAssignmentContext
    ) -> WorkerSpecSource:
        assert instance_id == _INSTANCE_ID
        assert context.project_id == _PROJECT_ID
        assert context.role == "frontend-developer"
        return WorkerSpecSource(
            agent_version_id=_VERSION_ID,
            definition=_definition(),
            source=VersionSource(
                source="builtin",
                package_installation_id=_INSTALLATION_ID,
                source_ref="agent_templates/frontend-developer",
            ),
        )

    async def release(self, instance_id: UUID) -> None:
        self.released.append(instance_id)

    async def retire(self, instance_id: UUID) -> None:
        self.retired.append(instance_id)


def _manager() -> tuple[MultiAgentManager, _Catalog, _Repository]:
    catalog = _Catalog()
    repository = _Repository()
    return (
        MultiAgentManager(
            package_catalog=catalog,
            repository=repository,
            task_context_provider=_TaskContextProvider(),
        ),
        catalog,
        repository,
    )


@pytest.mark.asyncio
async def test_worker_spec_matches_reference_golden_file() -> None:
    manager, _catalog, _repository = _manager()

    spec = await manager.worker_spec(_INSTANCE_ID, _TASK_ID)

    encoded = (
        json.dumps(
            spec.model_dump(mode="json"),
            sort_keys=True,
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    assert encoded == _GOLDEN_PATH.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_worker_spec_combines_instruction_skill_workflow_and_task() -> None:
    manager, catalog, _repository = _manager()

    spec = await manager.worker_spec(_INSTANCE_ID, _TASK_ID)

    assert spec.system_prompt == (
        "Follow the task specification.\n\n"
        "## Skill: accessible-ui-components\n"
        "Use accessible components.\n\n"
        "## Workflow: implement-ui-task\n"
        "1. understand: Read the task.\n"
        "2. implement: Make changes.\n\n"
        "## Task\n"
        "Title: Build button\n"
        "Acceptance criteria:\n"
        "- Keyboard accessible\n"
        "Write paths: src/button.tsx\n"
    )
    assert spec.skills == ("accessible-ui-components",)
    assert catalog.installation_ids == [_INSTALLATION_ID]


@pytest.mark.asyncio
async def test_worker_spec_uses_abstract_model_tier_without_host_paths() -> None:
    manager, _catalog, _repository = _manager()

    spec = await manager.worker_spec(_INSTANCE_ID, _TASK_ID)

    assert spec.model == "default"
    assert spec.model in {"fast", "default", "deep"}
    assert "/Users/" not in spec.system_prompt
    assert "/tmp/" not in spec.system_prompt
    assert spec.tools_requested == ("Read", "Edit")
    assert spec.permissions_declared == {"filesystem": {"read": ["workspace"]}}
    assert spec.default_resources == {
        "cpu": 1,
        "memory_mb": 2048,
        "disk_mb": 5120,
        "gpu": "none",
        "timeout_s": 1800,
    }
