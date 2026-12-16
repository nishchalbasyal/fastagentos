"""Pure helpers for M2.3 fixed-concurrency admission."""

from collections.abc import Mapping

from pydantic import JsonValue

from agentos.pillars.multi_agent_manager.interface import (
    AdmissionDecision,
    ResourceRequest,
    TaskAssignmentContext,
)

_GPU_RANK = {"none": 0, "optional": 1, "required": 2}


def effective_project_limit(context: TaskAssignmentContext) -> int:
    return 3 if context.project_max_concurrency is None else context.project_max_concurrency


def _numeric_resource(
    resources: Mapping[str, JsonValue], name: str, *, integer: bool
) -> int | float | None:
    value = resources.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{name} must be numeric")
    if integer and not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _maximum_resource(
    agent_resources: Mapping[str, JsonValue],
    task_resources: Mapping[str, JsonValue],
    name: str,
    *,
    integer: bool,
) -> int | float:
    agent_value = _numeric_resource(agent_resources, name, integer=integer)
    task_value = _numeric_resource(task_resources, name, integer=integer)
    values = [value for value in (agent_value, task_value) if value is not None]
    if not values:
        raise ValueError(f"{name} must be declared by the Agent or Task")
    return max(values)


def _gpu_requirement(
    agent_resources: Mapping[str, JsonValue], task_resources: Mapping[str, JsonValue]
) -> str:
    agent_gpu = agent_resources.get("gpu", "none")
    task_gpu = task_resources.get("gpu", "none")
    if not isinstance(agent_gpu, str) or agent_gpu not in _GPU_RANK:
        raise ValueError("gpu must be none, optional, or required")
    if not isinstance(task_gpu, str) or task_gpu not in _GPU_RANK:
        raise ValueError("gpu must be none, optional, or required")
    return max((agent_gpu, task_gpu), key=_GPU_RANK.__getitem__)


def build_resource_request(
    context: TaskAssignmentContext,
    agent_resources: Mapping[str, JsonValue],
    *,
    task_resources: Mapping[str, JsonValue] | None = None,
) -> ResourceRequest:
    declared_task_resources = context.task_resources if task_resources is None else task_resources
    priority = declared_task_resources.get("priority", 50)
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise ValueError("priority must be an integer")
    return ResourceRequest(
        kind="worker",
        cpu=_maximum_resource(agent_resources, declared_task_resources, "cpu", integer=False),
        memory_mb=_maximum_resource(
            agent_resources, declared_task_resources, "memory_mb", integer=True
        ),
        disk_mb=_maximum_resource(
            agent_resources, declared_task_resources, "disk_mb", integer=True
        ),
        gpu=_gpu_requirement(agent_resources, declared_task_resources),
        timeout_s=_maximum_resource(
            agent_resources, declared_task_resources, "timeout_s", integer=True
        ),
        priority=priority,
        project_id=context.project_id,
        task_id=context.task_id,
    )


def decide_admission(
    request: ResourceRequest, working_count: int, project_limit: int
) -> AdmissionDecision:
    if working_count < 0:
        raise ValueError("working_count must not be negative")
    if project_limit < 1:
        raise ValueError("project_limit must be positive")
    if working_count < project_limit:
        return AdmissionDecision(
            decision="launch",
            reason=f"{working_count} of {project_limit} Specialists are working",
        )
    return AdmissionDecision(
        decision="queue",
        reason=f"project concurrency limit reached ({working_count}/{project_limit})",
    )
