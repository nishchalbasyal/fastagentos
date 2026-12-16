"""Tests for the MultiAgent Manager public interface."""

from importlib import import_module
from types import ModuleType
from uuid import UUID

import pytest
from pydantic import ValidationError


def _interface() -> ModuleType:
    return import_module("agentos.pillars.multi_agent_manager.interface")


def test_assignment_accepts_each_documented_decision() -> None:
    interface = _interface()
    assignment_type = interface.Assignment
    for decision in ("launch", "queue", "reduce", "reject"):
        assignment = assignment_type(
            task_id=UUID("01890000-0000-7000-8000-000000000001"),
            agent_instance_id=UUID("01890000-0000-7000-8000-000000000002"),
            decision=decision,
            allocation_id=None,
            reason="capacity policy",
        )
        assert assignment.decision == decision
        admission = interface.AdmissionDecision(decision=decision, reason="capacity policy")
        assert admission.allocation_id is None
        with pytest.raises(ValidationError):
            interface.AdmissionDecision(
                decision=decision,
                reason="capacity policy",
                allocation_id=UUID("01890000-0000-7000-8000-000000000010"),
            )


def test_worker_spec_is_frozen_and_has_contract_fields() -> None:
    worker_spec_type = _interface().WorkerSpec
    assert set(worker_spec_type.model_fields) == {
        "agent_version_id",
        "system_prompt",
        "skills",
        "model",
        "tools_requested",
        "permissions_declared",
        "default_resources",
    }

    spec = worker_spec_type(
        agent_version_id=UUID("01890000-0000-7000-8000-000000000003"),
        system_prompt="Do the task.",
        skills=[],
        model="default",
        tools_requested=[],
        permissions_declared={},
        default_resources={},
    )
    with pytest.raises(ValidationError):
        spec.model = "deep"


def test_resource_request_rejects_negative_limits_and_unknown_gpu() -> None:
    request_type = _interface().ResourceRequest
    base = {
        "kind": "worker",
        "cpu": 1.0,
        "memory_mb": 1024,
        "disk_mb": 1024,
        "gpu": "none",
        "timeout_s": 60,
        "priority": 50,
        "project_id": UUID("01890000-0000-7000-8000-000000000004"),
        "task_id": UUID("01890000-0000-7000-8000-000000000005"),
    }
    for field in ("cpu", "memory_mb", "disk_mb", "timeout_s"):
        with pytest.raises(ValidationError):
            request_type.model_validate({**base, field: -1})
    with pytest.raises(ValidationError):
        request_type.model_validate({**base, "gpu": "unknown"})


def test_task_assignment_context_requires_role_and_project() -> None:
    context_type = _interface().TaskAssignmentContext
    values = {
        "project_id": UUID("01890000-0000-7000-8000-000000000006"),
        "task_id": UUID("01890000-0000-7000-8000-000000000007"),
        "role": "frontend-developer",
    }
    context_type(**values)
    with pytest.raises(ValidationError):
        context_type(**{key: value for key, value in values.items() if key != "role"})
    with pytest.raises(ValidationError):
        context_type(**{key: value for key, value in values.items() if key != "project_id"})


def test_task_assignment_context_project_limit_defaults_to_three() -> None:
    context_type = _interface().TaskAssignmentContext
    context = context_type(
        project_id=UUID("01890000-0000-7000-8000-000000000008"),
        task_id=UUID("01890000-0000-7000-8000-000000000009"),
        role="frontend-developer",
    )
    assert context.project_max_concurrency == 3
