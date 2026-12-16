"""Pure analysis of a Workspace diff: likely secrets, environment files and size."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from agentos.core.secret_patterns import find_secret
from agentos.pillars.feedback_agent.interface import Finding

MAX_CHANGED_PATHS = 500
MAX_DIFF_BYTES = 1024 * 1024
_DIFF_HEADER = re.compile(rb"^diff --git a/.* b/(.*)$")
_HUNK_HEADER = re.compile(rb"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass(frozen=True)
class DiffAnalysis:
    findings: tuple[Finding, ...]
    forbidden_content: bool


def _is_env_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return name == ".env" or name.startswith(".env.")


def analyse_diff(paths: Sequence[str], diff: bytes) -> DiffAnalysis:
    """Scan added lines for likely secrets; report findings by file and rule only."""
    findings: list[Finding] = []
    reported: set[tuple[str, str]] = set()
    for path in paths:
        if _is_env_file(path):
            findings.append(
                Finding(kind="diff", status="forbidden", detail="environment file", file=path)
            )
            reported.add((path, "environment file"))

    current: str | None = None
    line_no = 0
    for raw in diff.splitlines():
        if header := _DIFF_HEADER.match(raw):
            current = header.group(1).decode("utf-8", "replace")
            continue
        if hunk := _HUNK_HEADER.match(raw):
            line_no = int(hunk.group(1))
            continue
        if raw.startswith(b"Binary files ") and raw.endswith(b" differ"):
            findings.append(
                Finding(kind="diff", status="info", detail="binary file changed", file=current)
            )
            continue
        if raw.startswith(b"+++") or raw.startswith(b"---"):
            continue
        if raw.startswith(b"+"):
            rule = find_secret(raw[1:])
            if rule is not None and current is not None and (current, rule) not in reported:
                reported.add((current, rule))
                findings.append(
                    Finding(
                        kind="diff",
                        status="forbidden",
                        detail=f"likely secret ({rule}) in an added line",
                        file=current,
                        line=line_no,
                    )
                )
            line_no += 1
        elif not raw.startswith(b"-"):
            line_no += 1

    forbidden = any(finding.status == "forbidden" for finding in findings)
    if len(paths) > MAX_CHANGED_PATHS:
        findings.append(
            Finding(kind="diff", status="info", detail=f"large change: {len(paths)} paths")
        )
    if len(diff) > MAX_DIFF_BYTES:
        findings.append(
            Finding(kind="diff", status="info", detail=f"large diff: {len(diff)} bytes")
        )
    return DiffAnalysis(findings=tuple(findings), forbidden_content=forbidden)
