"""Deterministic Task-state and scheduling rules for tick() (ADR 0004)."""

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Final

from agentos.pillars.master_agent.interface import TaskStatus, TaskView

_TASK_EDGES: Final[dict[TaskStatus, frozenset[TaskStatus]]] = {
    "pending": frozenset({"ready", "cancelled"}),
    "ready": frozenset({"running", "blocked", "cancelled"}),
    "running": frozenset({"in_review", "blocked", "ready"}),
    "in_review": frozenset({"awaiting_approval", "done", "needs_changes", "blocked", "failed"}),
    "needs_changes": frozenset({"ready"}),
    "awaiting_approval": frozenset({"done", "blocked"}),
    "blocked": frozenset({"ready", "cancelled"}),
    "done": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}


class TaskTransitionError(Exception):
    """A Task status change that docs/AGENT_LIFECYCLE.md §3 does not allow."""

    def __init__(self, current: TaskStatus, target: TaskStatus) -> None:
        super().__init__(f"A Task cannot move from {current!r} to {target!r}.")
        self.current = current
        self.target = target


def check_task_transition(current: TaskStatus, target: TaskStatus) -> None:
    if target not in _TASK_EDGES[current]:
        raise TaskTransitionError(current, target)


def build_worker_prompt(task: TaskView, findings: Sequence[str] = ()) -> str:
    lines = [f"Task {task.key}: {task.title}", "", task.description or task.title]
    lines += ["", "Acceptance criteria:"]
    lines += [f"- {criterion}" for criterion in task.acceptance_criteria]
    if task.write_paths:
        lines += ["", f"Write paths: {', '.join(task.write_paths)}"]
    if findings:
        lines += ["", "Findings from the previous attempt:"]
        lines += [f"- {finding}" for finding in findings]
    return "\n".join(lines)


def path_overlaps(first: str, second: str) -> bool:
    left = first.rstrip("/")
    right = second.rstrip("/")
    return left == right or left.startswith(f"{right}/") or right.startswith(f"{left}/")


def write_paths_overlap(first: Sequence[str], second: Sequence[str]) -> bool:
    return any(path_overlaps(a, b) for a in first for b in second)


def task_overlaps_running(task: TaskView, running: Iterable[TaskView]) -> bool:
    return any(write_paths_overlap(task.write_paths, other.write_paths) for other in running)


def ready_tasks(tasks: Sequence[TaskView], running: Sequence[TaskView]) -> list[TaskView]:
    """Ready Tasks in priority order, skipping those overlapping a running Task's paths."""
    candidates = [task for task in tasks if task.status == "ready"]
    candidates.sort(
        key=lambda task: (
            -task.priority,
            task.ready_at.timestamp() if task.ready_at is not None else 0.0,
            str(task.task_id),
        )
    )
    active = list(running)
    ordered: list[TaskView] = []
    for task in candidates:
        if task_overlaps_running(task, active):
            continue
        ordered.append(task)
        # Two Tasks dispatched in one tick must not overlap either.
        active.append(task)
    return ordered


def dependencies_done(task: TaskView, by_key: dict[str, TaskView]) -> bool:
    return all(
        by_key.get(dependency) is not None and by_key[dependency].status == "done"
        for dependency in task.depends_on
    )


def ready_at_or_now(value: datetime | None, now: datetime) -> datetime:
    return value if value is not None else now
