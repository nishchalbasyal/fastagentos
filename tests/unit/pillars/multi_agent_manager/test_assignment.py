"""Tests for fixed-concurrency admission and resource request assembly."""

from importlib import import_module
from uuid import UUID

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

_PROJECT_ID = UUID("01890000-0000-7000-8000-000000000301")
_TASK_ID = UUID("01890000-0000-7000-8000-000000000302")
_TASK_ID_2 = UUID("01890000-0000-7000-8000-000000000303")
_VERSION_ID = UUID("01890000-0000-7000-8000-000000000304")
_INSTANCE_ID = UUID("01890000-0000-7000-8000-000000000305")


class _TaskContextProvider:
    def __init__(self, context: TaskAssignmentContext) -> None:
        self.context = context

    async def get_task_context(self, task_id: UUID) -> TaskAssignmentContext:
        assert task_id == self.context.task_id
        return self.context


class _RepeatedTaskContextProvider:
    def __init__(self, context: TaskAssignmentContext) -> None:
        self.context = context

    async def get_task_context(self, task_id: UUID) -> TaskAssignmentContext:
        return self.context.model_copy(update={"task_id": task_id})


class _Catalog:
    async def load_installed(self, installation_id: UUID) -> ValidatedPackage:
        raise AssertionError("assignment operations do not load packages")


class _AssignmentRepository:
    def __init__(self, *, has_active_version: bool = True, instance_count: int = 1) -> None:
        self.has_active_version = has_active_version
        self.instance_count = instance_count
        self.working_instance_ids: set[UUID] = set()
        self.assignment_calls: list[tuple[UUID, ResourceRequest, UUID, int]] = []
        self.release_events: list[UUID] = []

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        raise AssertionError("assignment operations do not register packages")

    async def active_versions(self, roles: tuple[str, ...]) -> list[RosterVersion]:
        raise AssertionError("assignment operations do not propose Rosters")

    async def recruit(
        self, project_id: UUID, requests: tuple[RecruitmentRequest, ...]
    ) -> list[AgentInstanceRef]:
        raise AssertionError("assignment operations do not recruit Specialists")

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
        if not self.has_active_version:
            return None
        return _VERSION_ID, {
            "cpu": 1.0,
            "memory_mb": 2048,
            "disk_mb": 5120,
            "gpu": "none",
            "timeout_s": 1800,
        }

    async def assign(
        self,
        context: TaskAssignmentContext,
        request: ResourceRequest,
        agent_version_id: UUID,
        project_limit: int,
    ) -> Assignment:
        self.assignment_calls.append((context.task_id, request, agent_version_id, project_limit))
        if len(self.working_instance_ids) >= project_limit or self.instance_count == 0:
            return Assignment(
                task_id=context.task_id, decision="queue", reason="capacity is unavailable"
            )
        self.working_instance_ids.add(_INSTANCE_ID)
        return Assignment(
            task_id=context.task_id,
            agent_instance_id=_INSTANCE_ID,
            decision="launch",
            reason="idle Specialist reserved",
        )

    async def release(self, instance_id: UUID) -> None:
        if instance_id in self.working_instance_ids:
            self.working_instance_ids.remove(instance_id)
            self.release_events.append(instance_id)

    async def retire(self, instance_id: UUID) -> None:
        raise AssertionError("assignment operations do not retire Specialists")

    async def worker_spec_source(
        self, instance_id: UUID, context: TaskAssignmentContext
    ) -> WorkerSpecSource:
        raise AssertionError("assignment operations do not build WorkerSpecs")


def _context(project_max_concurrency: int | None = 3) -> TaskAssignmentContext:
    return TaskAssignmentContext(
        project_id=_PROJECT_ID,
        task_id=_TASK_ID,
        role="frontend-developer",
        project_max_concurrency=project_max_concurrency,
    )


def _assignment_manager(
    context_provider: _RepeatedTaskContextProvider,
    repository: _AssignmentRepository,
) -> MultiAgentManager:
    return MultiAgentManager(
        package_catalog=_Catalog(),
        repository=repository,
        task_context_provider=context_provider,
    )


def test_fixed_concurrency_default_is_three() -> None:
    admission = import_module("agentos.pillars.multi_agent_manager.admission")
    context = _context(None)
    limit = admission.effective_project_limit(context)
    request = admission.build_resource_request(
        context, {"cpu": 1.0, "memory_mb": 1024, "disk_mb": 2048, "timeout_s": 600}
    )

    assert limit == 3
    assert (
        admission.decide_admission(request, working_count=2, project_limit=limit).decision
        == "launch"
    )
    assert (
        admission.decide_admission(request, working_count=3, project_limit=limit).decision
        == "queue"
    )


async def test_project_concurrency_override_is_respected() -> None:
    admission = import_module("agentos.pillars.multi_agent_manager.admission")
    provider = _TaskContextProvider(_context(2))
    context = await provider.get_task_context(_TASK_ID)
    limit = admission.effective_project_limit(context)
    request = admission.build_resource_request(
        context,
        {"cpu": 1.0, "memory_mb": 1024, "disk_mb": 2048, "timeout_s": 600},
    )

    assert limit == 2
    assert (
        admission.decide_admission(request, working_count=1, project_limit=limit).decision
        == "launch"
    )
    assert (
        admission.decide_admission(request, working_count=2, project_limit=limit).decision
        == "queue"
    )


def test_resource_request_uses_greater_resource_declarations() -> None:
    admission = import_module("agentos.pillars.multi_agent_manager.admission")
    request = admission.build_resource_request(
        _context(),
        {
            "cpu": 1.0,
            "memory_mb": 2048,
            "disk_mb": 5120,
            "timeout_s": 1800,
            "gpu": "none",
        },
        task_resources={
            "cpu": 2.0,
            "memory_mb": 1024,
            "disk_mb": 8192,
            "timeout_s": 600,
        },
    )

    assert (request.cpu, request.memory_mb, request.disk_mb, request.timeout_s) == (
        2.0,
        2048,
        8192,
        1800,
    )


def test_resource_request_gpu_uses_stricter_declaration() -> None:
    admission = import_module("agentos.pillars.multi_agent_manager.admission")
    context = _context()
    optional = admission.build_resource_request(
        context,
        {"cpu": 1.0, "memory_mb": 1024, "disk_mb": 2048, "timeout_s": 600, "gpu": "none"},
        task_resources={"gpu": "optional"},
    )
    required = admission.build_resource_request(
        context,
        {"cpu": 1.0, "memory_mb": 1024, "disk_mb": 2048, "timeout_s": 600, "gpu": "optional"},
        task_resources={"gpu": "required"},
    )

    assert optional.gpu == "optional"
    assert required.gpu == "required"


def test_queue_decision_preserves_request_and_has_no_allocation() -> None:
    admission = import_module("agentos.pillars.multi_agent_manager.admission")
    request = admission.build_resource_request(
        _context(),
        {"cpu": 1.0, "memory_mb": 1024, "disk_mb": 2048, "timeout_s": 600},
    )
    original_request = request.model_dump()

    decision = admission.decide_admission(request, working_count=3, project_limit=3)

    assert decision.decision == "queue"
    assert decision.allocation_id is None
    assert request.model_dump() == original_request


async def test_assign_launches_idle_instance_for_matching_role() -> None:
    repository = _AssignmentRepository()
    manager = _assignment_manager(_RepeatedTaskContextProvider(_context()), repository)

    assignment = await manager.assign(_TASK_ID)

    assert assignment.decision == "launch"
    assert assignment.agent_instance_id == _INSTANCE_ID
    assert repository.assignment_calls[0][0] == _TASK_ID
    assert repository.assignment_calls[0][2:] == (_VERSION_ID, 3)


async def test_assign_never_assigns_one_instance_to_two_tasks() -> None:
    repository = _AssignmentRepository()
    manager = _assignment_manager(_RepeatedTaskContextProvider(_context(1)), repository)

    first = await manager.assign(_TASK_ID)
    second = await manager.assign(_TASK_ID_2)

    assert first.decision == "launch"
    assert second.decision == "queue"
    assert first.agent_instance_id == _INSTANCE_ID
    assert second.agent_instance_id is None
    assert len(repository.working_instance_ids) == 1


async def test_assignment_skips_other_roles_and_disabled_versions() -> None:
    repository = _AssignmentRepository(has_active_version=False)
    manager = _assignment_manager(_RepeatedTaskContextProvider(_context()), repository)

    assignment = await manager.assign(_TASK_ID)

    assert assignment.decision == "reject"
    assert assignment.agent_instance_id is None
    assert repository.assignment_calls == []


async def test_release_is_idempotent_and_makes_instance_available() -> None:
    repository = _AssignmentRepository()
    manager = _assignment_manager(_RepeatedTaskContextProvider(_context()), repository)
    first = await manager.assign(_TASK_ID)
    assert first.agent_instance_id == _INSTANCE_ID

    await manager.release(_INSTANCE_ID)
    await manager.release(_INSTANCE_ID)
    next_assignment = await manager.assign(_TASK_ID_2)

    assert repository.release_events == [_INSTANCE_ID]
    assert next_assignment.decision == "launch"
    assert next_assignment.agent_instance_id == _INSTANCE_ID
