"""Tests for fixed-concurrency admission and resource request assembly."""

from importlib import import_module
from uuid import UUID

from agentos.pillars.multi_agent_manager.interface import TaskAssignmentContext

_PROJECT_ID = UUID("01890000-0000-7000-8000-000000000301")
_TASK_ID = UUID("01890000-0000-7000-8000-000000000302")


class _TaskContextProvider:
    def __init__(self, context: TaskAssignmentContext) -> None:
        self.context = context

    async def get_task_context(self, task_id: UUID) -> TaskAssignmentContext:
        assert task_id == self.context.task_id
        return self.context


def _context(project_max_concurrency: int | None = 3) -> TaskAssignmentContext:
    return TaskAssignmentContext(
        project_id=_PROJECT_ID,
        task_id=_TASK_ID,
        role="frontend-developer",
        project_max_concurrency=project_max_concurrency,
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
