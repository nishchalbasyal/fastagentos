"""The ProjectStateMachine: the only place that decides whether a Project may change status.

The allowed moves are the edges of the diagram in docs/AGENT_LIFECYCLE.md §2. Guards that need
data (a clean repository, a validated plan) are checked by the caller before it asks.
"""

from typing import Final

from agentos.pillars.master_agent.interface import IllegalTransitionError, ProjectStatus

_ALLOWED: Final[dict[ProjectStatus, frozenset[ProjectStatus]]] = {
    "draft": frozenset({"discovery", "cancelled"}),
    "discovery": frozenset({"planning", "cancelled"}),
    "planning": frozenset({"awaiting_plan_approval", "cancelled", "failed"}),
    "awaiting_plan_approval": frozenset({"planning", "executing", "cancelled"}),
    "executing": frozenset({"paused", "planning", "reviewing", "cancelled"}),
    "paused": frozenset({"executing", "cancelled"}),
    "reviewing": frozenset({"completed", "executing"}),
    "completed": frozenset(),
    "cancelled": frozenset(),
    "failed": frozenset(),
}


def check_transition(current: ProjectStatus, target: ProjectStatus) -> None:
    """Return if `current → target` is allowed; raise IllegalTransitionError otherwise."""
    if target not in _ALLOWED[current]:
        raise IllegalTransitionError(current, target)
