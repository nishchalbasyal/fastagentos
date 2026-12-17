"""Deterministic capability-based recruitment and ranking (ADR 0016 decision 5)."""

from collections.abc import Sequence
from typing import Final

from agentos.pillars.multi_agent_manager.interface import (
    RosterCandidate,
    TaskRequirement,
    TaskRosterEntry,
)

_TIER_COST: Final[dict[str, int]] = {"fast": 0, "default": 1, "deep": 2}


def coverage_count(required: Sequence[str], capabilities: Sequence[str]) -> int:
    """How many of the Task's required capabilities a candidate covers."""
    return len(set(required) & set(capabilities))


def rank_candidates(
    required: Sequence[str],
    candidates: Sequence[RosterCandidate],
    *,
    excluded_agent_version_ids: Sequence[object] = (),
) -> list[RosterCandidate]:
    """Order candidates by coverage, evaluation history, Model tier cost, then newest.

    Evaluation history prefers more `pass` verdicts, then fewer non-pass verdicts (a candidate
    with no history sits between one with passes and one with failures). The newest version
    wins a remaining tie; the version id breaks a timestamp tie deterministically.
    """
    excluded = {str(version_id) for version_id in excluded_agent_version_ids}
    eligible = [
        candidate for candidate in candidates if str(candidate.agent_version_id) not in excluded
    ]
    return sorted(
        eligible,
        key=lambda candidate: (
            -coverage_count(required, candidate.capabilities),
            -candidate.evaluation_passes,
            candidate.evaluation_other,
            _TIER_COST.get(candidate.model_tier, 1),
            -candidate.created_at.timestamp(),
            str(candidate.agent_version_id),
        ),
    )


def select_roster_entry(
    requirement: TaskRequirement, candidates: Sequence[RosterCandidate]
) -> TaskRosterEntry:
    """Choose the best candidate for one Task and report any uncovered capabilities."""
    ranked = rank_candidates(
        requirement.required_capabilities,
        candidates,
        excluded_agent_version_ids=requirement.excluded_agent_version_ids,
    )
    if not ranked:
        return TaskRosterEntry(
            task_id=requirement.task_id,
            uncovered_capabilities=tuple(requirement.required_capabilities),
        )
    selected = ranked[0]
    covered = set(selected.capabilities)
    uncovered = tuple(
        capability for capability in requirement.required_capabilities if capability not in covered
    )
    return TaskRosterEntry(
        task_id=requirement.task_id,
        agent_version_id=selected.agent_version_id,
        role=selected.role,
        capabilities=selected.capabilities,
        uncovered_capabilities=uncovered,
        permissions=selected.permissions,
    )
