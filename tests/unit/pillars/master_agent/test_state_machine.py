"""The ProjectStateMachine allows exactly the transitions in docs/AGENT_LIFECYCLE.md §2."""

import itertools

import pytest

from agentos.pillars.master_agent.interface import IllegalTransitionError, ProjectStatus
from agentos.pillars.master_agent.state_machine import check_transition

# Copied from the state diagram in docs/AGENT_LIFECYCLE.md §2, edge by edge.
ALLOWED = {
    ("draft", "discovery"),
    ("discovery", "planning"),
    ("planning", "awaiting_plan_approval"),
    ("awaiting_plan_approval", "planning"),
    ("awaiting_plan_approval", "executing"),
    ("executing", "paused"),
    ("paused", "executing"),
    ("executing", "planning"),
    ("executing", "reviewing"),
    ("reviewing", "completed"),
    ("reviewing", "executing"),
    ("draft", "cancelled"),
    ("discovery", "cancelled"),
    ("planning", "cancelled"),
    ("awaiting_plan_approval", "cancelled"),
    ("executing", "cancelled"),
    ("paused", "cancelled"),
    ("planning", "failed"),
}
STATUSES: tuple[ProjectStatus, ...] = (
    "draft",
    "discovery",
    "planning",
    "awaiting_plan_approval",
    "executing",
    "paused",
    "reviewing",
    "completed",
    "cancelled",
    "failed",
)


@pytest.mark.parametrize(("current", "target"), sorted(ALLOWED))
def test_allowed_transitions_pass(current: ProjectStatus, target: ProjectStatus) -> None:
    check_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [pair for pair in itertools.product(STATUSES, STATUSES) if pair not in ALLOWED],
)
def test_every_other_transition_is_refused(current: ProjectStatus, target: ProjectStatus) -> None:
    with pytest.raises(IllegalTransitionError) as raised:
        check_transition(current, target)
    assert raised.value.current == current
    assert raised.value.target == target


def test_terminal_states_have_no_way_out() -> None:
    for terminal in ("completed", "cancelled", "failed"):
        for target in STATUSES:
            with pytest.raises(IllegalTransitionError):
                check_transition(terminal, target)
