"""The planning session and deterministic validation of its proposed Plan (ADR 0004).

Prompts and output schemas are versioned in code (CORE_PILLARS.md §5).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from pydantic import JsonValue, ValidationError

from agentos.pillars.master_agent.interface import PlanDraft, TaskDraft
from agentos.services.packages.capabilities import CAPABILITIES

PLANNING_PROMPT_VERSION: Final = "planning-v1"
MAX_PLAN_ATTEMPTS: Final = 2

PLANNING_SYSTEM_PROMPT: Final = (
    "You are the Master Agent of AgentOS. Turn the Project goal and the user's answers into a "
    "small Plan of Tasks for Specialists. Use the curated capability tags that describe what "
    "each Task needs; do not use tool permissions as capabilities. Give every Task: a unique "
    "key, a title, a role label, its required capabilities, clear testable acceptance criteria, "
    "the keys of Tasks it depends on, repository-relative write paths inside the Project, an "
    "optional suggested workflow, a reviewer capability, a priority from 0 to 100 and an "
    "estimated cost in USD. Dependencies must form a DAG. Keep the sum of estimates inside the "
    "Project budget. Return milestones when they make the Plan clearer. You cannot run tools or "
    "read files."
)

PLANNING_OUTPUT_SCHEMA: Final[dict[str, JsonValue]] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "milestones", "tasks"],
    "properties": {
        "summary": {"type": "string"},
        "milestones": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "description"],
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": ["string", "null"]},
                },
            },
        },
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "key",
                    "title",
                    "description",
                    "role",
                    "required_capabilities",
                    "acceptance_criteria",
                    "depends_on",
                    "write_paths",
                    "suggested_workflow",
                    "reviewer_capability",
                    "estimated_cost_usd",
                    "priority",
                    "resources",
                ],
                "properties": {
                    "key": {"type": "string"},
                    "title": {"type": "string"},
                    "description": {"type": ["string", "null"]},
                    "role": {"type": "string"},
                    "required_capabilities": {"type": "array", "items": {"type": "string"}},
                    "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                    "write_paths": {"type": "array", "items": {"type": "string"}},
                    "suggested_workflow": {"type": ["string", "null"]},
                    "reviewer_capability": {"type": "string"},
                    "estimated_cost_usd": {"type": "number", "minimum": 0},
                    "priority": {"type": "integer", "minimum": 0, "maximum": 100},
                    "resources": {"type": "object"},
                },
            },
        },
    },
}


@dataclass(frozen=True)
class PlanValidation:
    """Domain validation result for one parsed PlanDraft."""

    errors: tuple[str, ...] = ()
    flagged_capabilities: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return not self.errors


def build_planning_prompt(
    name: str,
    goal: str,
    answers: Sequence[tuple[str, str | None, str]],
    budget_usd: Decimal,
    retry_reason: str | None = None,
) -> str:
    """The user-turn planning prompt, including the answers and any previous refusal."""
    lines = [
        f"Project name: {name}",
        f"Project budget (USD): {budget_usd}",
        "",
        "Goal, in the user's words:",
        goal,
        "",
        "Discovery questions and the user's answers:",
    ]
    if answers:
        for question, answer, state in answers:
            shown = answer if state == "answered" and answer is not None else "skipped"
            lines.append(f"- {question}\n  Answer: {shown}")
    else:
        lines.append("- (no clarifying questions were needed)")
    if retry_reason is not None:
        lines += [
            "",
            f"Your previous Plan was refused ({retry_reason}). Fix these problems and answer "
            "again, following the schema exactly.",
        ]
    return "\n".join(lines)


def parse_plan(output: Mapping[str, object] | None) -> tuple[PlanDraft | None, tuple[str, ...]]:
    """Parse the model output into a PlanDraft, or return concise schema errors."""
    if output is None:
        return None, ("the answer did not include structured output",)
    try:
        plan = PlanDraft.model_validate(dict(output))
    except ValidationError as error:
        reasons: list[str] = []
        for item in error.errors()[:5]:
            location = ".".join(str(part) for part in item["loc"])
            reasons.append(f"{location}: {item['msg']}")
        return None, tuple(reasons)
    return plan, ()


def _write_path_error(path: str) -> str | None:
    """The same repository-relative write path rules the Repo Manager enforces."""
    if (
        not path
        or path == "."
        or path.startswith("/")
        or path.startswith(":")
        or "\x00" in path
        or "\\" in path
        or any(part in {".", ".."} for part in path.split("/"))
        or any(character in path for character in "*?[]")
    ):
        return f"write path {path!r} is not allowed"
    return None


def _find_cycles(keys: Sequence[str], dependencies: Mapping[str, Sequence[str]]) -> list[str]:
    """Return one concrete dependency cycle, if any, in deterministic order."""
    state: dict[str, int] = {key: 0 for key in keys}
    stack: list[str] = []

    def visit(key: str) -> list[str] | None:
        state[key] = 1
        stack.append(key)
        for dependency in sorted(dependencies.get(key, ())):
            if dependency not in state:
                continue
            if state[dependency] == 1:
                start = stack.index(dependency)
                return [*stack[start:], dependency]
            if state[dependency] == 0:
                found = visit(dependency)
                if found is not None:
                    return found
        stack.pop()
        state[key] = 2
        return None

    for key in sorted(keys):
        if state[key] == 0:
            cycle = visit(key)
            if cycle is not None:
                return cycle
    return []


def validate_plan(plan: PlanDraft, budget_usd: Decimal) -> PlanValidation:
    """Validate a PlanDraft with code; unknown capabilities are flagged, never dropped."""
    errors: list[str] = []
    flags: list[str] = []

    if not plan.summary.strip():
        errors.append("Plan summary must not be blank")

    keys: list[str] = []
    key_set: set[str] = set()
    for task in plan.tasks:
        key = task.key.strip()
        if not key:
            errors.append("Task key must not be blank")
            continue
        if key in key_set:
            errors.append(f"Task key {key!r} is duplicated")
        key_set.add(key)
        keys.append(key)

    for task in plan.tasks:
        label = task.key.strip() or "<blank key>"
        if not task.title.strip():
            errors.append(f"Task {label} title must not be blank")
        if not task.role.strip():
            errors.append(f"Task {label} role must not be blank")
        if not task.reviewer_capability.strip():
            errors.append(f"Task {label} reviewer_capability must not be blank")

        criteria = [criterion.strip() for criterion in task.acceptance_criteria]
        if any(not criterion for criterion in criteria):
            errors.append(f"Task {label} has a blank acceptance criterion")
        if len(set(criteria)) != len(criteria):
            errors.append(f"Task {label} has duplicate acceptance criteria")

        capabilities = [capability.strip() for capability in task.required_capabilities]
        if not capabilities or any(not capability for capability in capabilities):
            errors.append(f"Task {label} has a blank required capability")
        if len(set(capabilities)) != len(capabilities):
            errors.append(f"Task {label} has duplicate required capabilities")
        for capability in capabilities:
            if capability and capability not in CAPABILITIES and capability not in flags:
                flags.append(capability)
        reviewer = task.reviewer_capability.strip()
        if reviewer and reviewer not in CAPABILITIES and reviewer not in flags:
            flags.append(reviewer)

        depends_on = list(task.depends_on)
        if len(set(depends_on)) != len(depends_on):
            errors.append(f"Task {label} has duplicate dependencies")
        for dependency in depends_on:
            if dependency == label:
                errors.append(f"Task {label} cannot depend on itself")
            elif dependency not in key_set:
                errors.append(f"Task {label} depends on unknown Task {dependency!r}")

        for path in task.write_paths:
            problem = _write_path_error(path)
            if problem is not None:
                errors.append(f"Task {label} {problem}")

    task_titles = list(plan.milestones)
    if any(not milestone.title.strip() for milestone in task_titles):
        errors.append("Milestone title must not be blank")

    dependencies = {
        task.key.strip(): list(task.depends_on) for task in plan.tasks if task.key.strip()
    }
    if not any("depends on itself" in error for error in errors):
        cycle = _find_cycles(keys, dependencies)
        if cycle:
            errors.append(f"Dependency cycle: {' -> '.join(cycle)}")

    estimate = sum((task.estimated_cost_usd for task in plan.tasks), Decimal("0"))
    if estimate > budget_usd:
        errors.append(f"Estimated cost {estimate} USD exceeds Project budget {budget_usd} USD")

    return PlanValidation(errors=tuple(errors), flagged_capabilities=tuple(flags))


def task_capabilities(task: TaskDraft) -> tuple[str, ...]:
    """The Task's required capabilities as stored, trimmed and in order."""
    return tuple(capability.strip() for capability in task.required_capabilities)
