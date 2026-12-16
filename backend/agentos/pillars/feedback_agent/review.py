"""The acceptance review: its prompt, its output schema, and parsing of its answer."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from agentos.pillars.feedback_agent.interface import Finding

MAX_REVIEW_DIFF_BYTES = 200 * 1024

REVIEW_SYSTEM_PROMPT = (
    "You review a Specialist's change against its acceptance criteria. You cannot run "
    "anything or change anything. Judge each criterion from the diff alone: `met` only when "
    "the diff shows it is satisfied, otherwise `not_met`, with a short reason."
)

REVIEW_OUTPUT_SCHEMA: dict[str, JsonValue] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["criteria"],
    "properties": {
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["criterion", "status", "detail"],
                "properties": {
                    "criterion": {"type": "string"},
                    "status": {"enum": ["met", "not_met"]},
                    "detail": {"type": "string"},
                },
            },
        }
    },
}


class _CriterionVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    criterion: str
    status: Literal["met", "not_met"]
    detail: str


class _ReviewAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    criteria: list[_CriterionVerdict]


@dataclass(frozen=True)
class ReviewPrompt:
    text: str
    truncated: bool


def build_review_prompt(criteria: Sequence[str], paths: Sequence[str], diff: bytes) -> ReviewPrompt:
    """Build the review prompt; the diff is cut at `MAX_REVIEW_DIFF_BYTES`."""
    truncated = len(diff) > MAX_REVIEW_DIFF_BYTES
    shown = diff[:MAX_REVIEW_DIFF_BYTES].decode("utf-8", "replace")
    lines = ["Acceptance criteria:"]
    lines += [f"{number}. {criterion}" for number, criterion in enumerate(criteria, 1)]
    lines += ["", f"Changed paths ({len(paths)}):"]
    lines += [f"- {path}" for path in paths]
    lines += ["", "Diff:", shown]
    if truncated:
        lines += [
            "",
            f"[The diff was cut after {MAX_REVIEW_DIFF_BYTES} of {len(diff)} bytes. "
            "Judge only what is shown; a criterion you cannot confirm is not_met.]",
        ]
    lines += ["", "Answer with one entry per criterion, using each criterion's exact text."]
    return ReviewPrompt(text="\n".join(lines), truncated=truncated)


def parse_review(
    output: Mapping[str, object] | None, criteria: Sequence[str]
) -> tuple[Finding, ...] | None:
    """Return one finding per criterion, in criteria order, or None for an invalid answer."""
    if output is None:
        return None
    try:
        answer = _ReviewAnswer.model_validate(dict(output))
    except ValidationError:
        return None
    by_criterion = {item.criterion: item for item in answer.criteria}
    if len(answer.criteria) != len(criteria) or set(by_criterion) != set(criteria):
        return None
    return tuple(
        Finding(
            kind="criterion",
            status=by_criterion[criterion].status,
            detail=by_criterion[criterion].detail,
            criterion=criterion,
        )
        for criterion in criteria
    )
