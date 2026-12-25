"""The discovery session: its prompt, its output schema, and parsing of its answer.

The prompt version is part of the code (CORE_PILLARS.md §5): change DISCOVERY_PROMPT_VERSION
whenever the prompt or the schema changes.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

DISCOVERY_PROMPT_VERSION: Final = "discovery-v1"
MAX_QUESTIONS: Final = 8

DISCOVERY_SYSTEM_PROMPT: Final = (
    "You are the Master Agent of AgentOS. Before anyone plans or writes code, you find out "
    "what the user really wants. Read the Project goal and ask only the clarifying questions "
    "whose answers would change the plan: scope, users, constraints, must-haves, things to "
    f"avoid. Ask at most {MAX_QUESTIONS}, most important first, one topic per question, each "
    "with a one-sentence rationale. If the goal is already clear enough to plan, return an "
    "empty list. You cannot run tools or read files."
)

DISCOVERY_OUTPUT_SCHEMA: Final[dict[str, JsonValue]] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["questions"],
    "properties": {
        "questions": {
            "type": "array",
            "maxItems": MAX_QUESTIONS,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["question", "rationale"],
                "properties": {
                    "question": {"type": "string"},
                    "rationale": {"type": "string"},
                },
            },
        }
    },
}


class _Question(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    question: str = Field(min_length=1, max_length=1000)
    rationale: str = Field(max_length=1000)


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    questions: list[_Question] = Field(max_length=MAX_QUESTIONS)


@dataclass(frozen=True)
class ParsedQuestion:
    question: str
    rationale: str | None


def build_discovery_prompt(name: str, goal: str, retry_reason: str | None = None) -> str:
    """The user-turn prompt; on a retry it says why the previous answer was refused."""
    lines = [f"Project name: {name}", "", "Goal, in the user's words:", goal]
    if retry_reason is not None:
        lines += [
            "",
            f"Your previous answer was refused ({retry_reason}). Answer again, following the "
            "schema exactly.",
        ]
    return "\n".join(lines)


def parse_questions(output: Mapping[str, object] | None) -> tuple[ParsedQuestion, ...] | None:
    """The questions in order, or None if the answer breaks the schema or repeats a question."""
    if output is None:
        return None
    try:
        answer = _Answer.model_validate(dict(output))
    except ValidationError:
        return None
    questions = tuple(
        ParsedQuestion(item.question.strip(), item.rationale.strip() or None)
        for item in answer.questions
    )
    texts = [question.question.casefold() for question in questions]
    if any(not text for text in texts) or len(set(texts)) != len(texts):
        return None
    return questions
