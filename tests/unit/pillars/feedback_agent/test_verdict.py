import pytest

from agentos.pillars.feedback_agent.interface import Verdict
from agentos.pillars.feedback_agent.verdict import VerdictFacts, synthesize


def facts(**overrides: object) -> VerdictFacts:
    values: dict[str, object] = {
        "evaluator_broke": False,
        "scope_violations": (),
        "required_check_failed": False,
        "review": "accepted",
        "forbidden_content": False,
    }
    values.update(overrides)
    return VerdictFacts(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, "pass"),
        ({"scope_violations": ("secrets.txt",)}, "fail"),
        ({"required_check_failed": True}, "needs_changes"),
        ({"review": "rejected"}, "needs_changes"),
        ({"forbidden_content": True}, "needs_changes"),
        ({"review": "unavailable"}, "pass"),
        (
            {"scope_violations": ("x",), "required_check_failed": True, "review": "rejected"},
            "fail",
        ),
        ({"evaluator_broke": True, "scope_violations": ("x",)}, "error"),
        ({"evaluator_broke": True}, "error"),
    ],
)
def test_verdict_table(overrides: dict[str, object], expected: Verdict) -> None:
    assert synthesize(facts(**overrides)) == expected
