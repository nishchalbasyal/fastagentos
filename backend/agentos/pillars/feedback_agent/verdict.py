"""Verdict synthesis by the fixed rules of CORE_PILLARS §7: a pure function."""

from dataclasses import dataclass
from typing import Literal

from agentos.pillars.feedback_agent.interface import Verdict

ReviewOutcome = Literal["accepted", "rejected", "unavailable"]


@dataclass(frozen=True)
class VerdictFacts:
    """Everything the verdict depends on, gathered by one evaluation."""

    evaluator_broke: bool
    scope_violations: tuple[str, ...]
    required_check_failed: bool
    review: ReviewOutcome
    forbidden_content: bool


def synthesize(facts: VerdictFacts) -> Verdict:
    """Return the verdict. An evaluator break is `error` whatever else happened."""
    if facts.evaluator_broke:
        return "error"
    if facts.scope_violations:
        return "fail"
    if facts.required_check_failed or facts.review == "rejected" or facts.forbidden_content:
        return "needs_changes"
    return "pass"
