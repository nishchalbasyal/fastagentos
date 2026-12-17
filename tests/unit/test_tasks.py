from typing import Any

from scripts import tasks


def _issue(
    state: str = "OPEN", labels: tuple[str, ...] = (), blockers: tuple[tuple[int, str], ...] = ()
) -> dict[str, Any]:
    return {
        "state": state,
        "labels": [{"name": name} for name in labels],
        "blockedBy": {"nodes": [{"number": n, "state": s} for n, s in blockers]},
    }


def test_parse_tasks_expands_ranges_and_ignores_other_tables() -> None:
    markdown = (
        "| Task | What | Issues | Needs first |\n|---|---|---|---|\n"
        "| **M9** | Thing | #62-64, #72 (O), #73 (W, O) | #80 M2.6 |\n"
        "| `ready` | nothing blocks #1 | automatic |\n"
    )
    assert tasks.parse_tasks(markdown) == [tasks.Task("M9", "Thing", (62, 63, 64, 72, 73))]


def test_blueprint_lists_each_issue_in_one_task_only() -> None:
    parsed = tasks.parse_tasks(tasks.BLUEPRINT.read_text(encoding="utf-8"))
    numbers = [number for task in parsed for number in task.issues]
    assert numbers
    assert len(numbers) == len(set(numbers))
    assert len({task.id for task in parsed}) == len(parsed)


def test_issue_status() -> None:
    assert tasks.issue_status(_issue("CLOSED", ("in review",))) == "done"
    assert tasks.issue_status(_issue(labels=("in progress",))) == "in progress"
    assert tasks.issue_status(_issue(labels=("ready-for-agent",))) == "ready"
    assert tasks.issue_status(_issue(blockers=((57, "CLOSED"),))) == "ready"
    assert tasks.issue_status(_issue(blockers=((57, "CLOSED"), (62, "OPEN")))) == "waits for #62"


def test_task_status() -> None:
    assert tasks.task_status(["done", "done"]) == "done"
    assert tasks.task_status(["done", "in progress", "ready"]) == "in progress"
    assert tasks.task_status(["done", "ready", "waits for #62"]) == "ready"
    assert tasks.task_status(["done", "waits for #62"]) == "waiting"


def test_unlisted_names_open_issues_without_a_task() -> None:
    issues = {1: _issue(), 2: _issue(), 3: _issue("CLOSED"), 56: _issue()}
    assert tasks.unlisted([tasks.Task("M9", "Thing", (1,))], issues) == [2]
