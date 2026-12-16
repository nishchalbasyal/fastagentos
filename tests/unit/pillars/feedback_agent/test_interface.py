import uuid

import pytest
from pydantic import ValidationError

import agentos.pillars.feedback_agent as package
from agentos.pillars.feedback_agent import interface
from agentos.pillars.feedback_agent.interface import (
    CheckRequest,
    EvaluationRequest,
    HumanFeedbackInput,
)

COMMIT = "a" * 40


def request(**overrides: object) -> EvaluationRequest:
    values: dict[str, object] = {
        "project_id": uuid.uuid4(),
        "task_id": uuid.uuid4(),
        "workspace_id": uuid.uuid4(),
        "agent_version_id": uuid.uuid4(),
        "evaluated_commit": COMMIT,
        "acceptance_criteria": ("works",),
        "checks": (CheckRequest(name="tests", command="pytest"),),
        "attempt": 1,
    }
    values.update(overrides)
    return EvaluationRequest.model_validate(values)


def test_request_requires_criteria_commit_and_positive_attempt() -> None:
    assert request().attempt == 1
    for bad in (
        {"acceptance_criteria": ()},
        {"evaluated_commit": "a" * 39},
        {"evaluated_commit": "g" * 40},
        {"attempt": 0},
    ):
        with pytest.raises(ValidationError):
            request(**bad)


def test_human_feedback_needs_rating_or_comment() -> None:
    target = uuid.uuid4()
    assert HumanFeedbackInput(target_type="task", target_id=target, rating=5).rating == 5
    assert HumanFeedbackInput(target_type="session", target_id=target, comment="ok").comment == "ok"
    for bad in ({}, {"rating": 0}, {"rating": 6}):
        with pytest.raises(ValidationError):
            HumanFeedbackInput.model_validate(
                {"target_type": "evaluation", "target_id": target, **bad}
            )
    with pytest.raises(ValidationError):
        HumanFeedbackInput.model_validate(
            {"target_type": "project", "target_id": target, "rating": 3}
        )


def test_models_are_frozen() -> None:
    with pytest.raises(ValidationError):
        request().attempt = 2  # type: ignore[misc]


def test_package_root_exports_only_the_interface() -> None:
    assert package.__all__
    for name in package.__all__:
        assert getattr(package, name) is getattr(interface, name)


def test_request_refuses_repeated_criteria() -> None:
    with pytest.raises(ValidationError):
        request(acceptance_criteria=("works", "works"))
