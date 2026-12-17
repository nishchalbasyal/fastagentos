#!/usr/bin/env python3
"""Show the live status of the tasks listed in docs/agents/BLUEPRINT.md.

    python3 scripts/tasks.py          every task
    python3 scripts/tasks.py M2.6     the issues of one task

The blueprint's table says which issues a task covers; GitHub says how far they are.
"""

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BLUEPRINT = Path(__file__).resolve().parent.parent / "docs" / "agents" / "BLUEPRINT.md"
TRACKERS = {47, 56}  # they group other issues and are not work themselves
WORK_LABELS = ("in review", "in progress")
_ROW = re.compile(r"^\| \*\*(?P<id>[^*]+)\*\* \| (?P<title>[^|]+) \| (?P<issues>[^|]+) \|")


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    issues: tuple[int, ...]


def parse_tasks(markdown: str) -> list[Task]:
    """Read the task rows; `#62-66` is a range."""
    tasks = []
    for line in markdown.splitlines():
        if match := _ROW.match(line):
            numbers: list[int] = []
            for first, last in re.findall(r"#(\d+)(?:-(\d+))?", match["issues"]):
                numbers.extend(range(int(first), int(last or first) + 1))
            tasks.append(Task(match["id"], match["title"].strip(), tuple(numbers)))
    return tasks


def issue_status(issue: dict[str, Any]) -> str:
    if issue["state"] == "CLOSED":
        return "done"
    labels = {label["name"] for label in issue["labels"]}
    for label in WORK_LABELS:
        if label in labels:
            return label
    blockers = [f"#{n['number']}" for n in issue["blockedBy"]["nodes"] if n["state"] == "OPEN"]
    return f"waits for {', '.join(blockers)}" if blockers else "ready"


def task_status(statuses: list[str]) -> str:
    if all(status == "done" for status in statuses):
        return "done"
    for status in (*WORK_LABELS, "ready"):
        if status in statuses:
            return status
    return "waiting"


def unlisted(tasks: list[Task], issues: dict[int, dict[str, Any]]) -> list[int]:
    """Open issues that no task covers."""
    listed = TRACKERS | {number for task in tasks for number in task.issues}
    return sorted(n for n, issue in issues.items() if issue["state"] == "OPEN" and n not in listed)


def _fetch() -> dict[int, dict[str, Any]]:
    command = ["gh", "issue", "list", "--state", "all", "--limit", "1000"]
    command += ["--json", "number,title,state,labels,blockedBy"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
    except FileNotFoundError:
        sys.exit("tasks: the GitHub CLI `gh` is not installed")
    except subprocess.CalledProcessError as error:
        sys.exit(f"tasks: cannot read GitHub issues: {error.stderr.strip()}")
    return {issue["number"]: issue for issue in json.loads(result.stdout)}


def main(argv: list[str]) -> int:
    tasks = parse_tasks(BLUEPRINT.read_text(encoding="utf-8"))
    wanted = [task for task in tasks if not argv or task.id.lower() == argv[0].lower()]
    if not wanted:
        print(f"tasks: no task {argv[0]!r}; known: {', '.join(t.id for t in tasks)}")
        return 2
    issues = _fetch()
    for task in wanted:
        found = [issues[number] for number in task.issues if number in issues]
        rows = [(issue, issue_status(issue)) for issue in found]
        statuses = [status for _, status in rows]
        done = statuses.count("done")
        print(
            f"{task.id:8} {task_status(statuses):12} {done}/{len(task.issues)} done  {task.title}"
        )
        if argv:
            for issue, status in rows:
                print(f"  #{issue['number']:<4} {status:24} {issue['title']}")
    if missing := unlisted(tasks, issues):
        print("Open issues in no task: " + ", ".join(f"#{number}" for number in missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
