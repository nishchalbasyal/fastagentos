"""Pure analysis of a Workspace diff: likely secrets, environment files and size."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from agentos.core.secret_patterns import find_secret
from agentos.pillars.feedback_agent.interface import Finding

MAX_CHANGED_PATHS = 500
MAX_DIFF_BYTES = 1024 * 1024
_DIFF_HEADER = re.compile(
    rb'^diff --git (?:"a/(?:[^"\\]|\\.)*"|a/.*?) (?:"b/((?:[^"\\]|\\.)*)"|b/(.*))$'
)
_HUNK_HEADER = re.compile(rb"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_ESCAPES = {
    b"n": b"\n",
    b"t": b"\t",
    b'"': b'"',
    b"\\": b"\\",
    b"a": b"\a",
    b"b": b"\b",
    b"f": b"\f",
    b"r": b"\r",
    b"v": b"\v",
}
_ESCAPE = re.compile(rb"\\([0-7]{3}|.)")


def _unquote(raw: bytes) -> str:
    """Decode a path as git prints it: C-style quoted when it holds unusual bytes."""
    if raw.startswith(b'"') and raw.endswith(b'"') and len(raw) >= 2:
        raw = _ESCAPE.sub(
            lambda m: (
                bytes([int(m.group(1), 8)])
                if len(m.group(1)) == 3
                else _ESCAPES.get(m.group(1), m.group(1))
            ),
            raw[1:-1],
        )
    return raw.decode("utf-8", "replace")


def _side_path(raw: bytes, prefix: bytes) -> str | None:
    """The path of a `--- a/x` or `+++ b/x` header line, or None for /dev/null."""
    rest = raw[4:]
    if rest == b"/dev/null":
        return None
    quoted = rest.startswith(b'"')
    body = rest[1:] if quoted else rest
    if body.startswith(prefix):
        body = body[len(prefix) :]
    return _unquote(b'"' + body if quoted else body)


@dataclass(frozen=True)
class DiffAnalysis:
    findings: tuple[Finding, ...]
    forbidden_content: bool


def _is_env_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return name == ".env" or name.startswith(".env.")


def _removed_paths(diff: bytes) -> set[str]:
    """Paths the diff deletes or renames away; they are not content the Specialist added."""
    removed: set[str] = set()
    old: str | None = None
    for raw in diff.splitlines():
        if raw.startswith(b"diff --git "):
            old = None
        elif raw.startswith(b"rename from "):
            removed.add(_unquote(raw[len(b"rename from ") :]))
        elif raw.startswith(b"--- "):
            old = _side_path(raw, b"a/")
        elif raw == b"+++ /dev/null" and old is not None:
            removed.add(old)
    return removed


def analyse_diff(paths: Sequence[str], diff: bytes) -> DiffAnalysis:
    """Scan added lines for likely secrets; report findings by file and rule only.

    A likely secret whose file cannot be named still counts (fail closed).
    """
    findings: list[Finding] = []
    reported: set[tuple[str | None, str]] = set()
    removed = _removed_paths(diff)
    for path in paths:
        if _is_env_file(path) and path not in removed:
            findings.append(
                Finding(kind="diff", status="forbidden", detail="environment file", file=path)
            )
            reported.add((path, "environment file"))

    current: str | None = None
    in_header = False
    line_no = 0
    for raw in diff.splitlines():
        if header := _DIFF_HEADER.match(raw):
            quoted, plain = header.group(1), header.group(2)
            current = (
                _unquote(b'"' + quoted + b'"')
                if quoted is not None
                else (plain.decode("utf-8", "replace") if plain is not None else None)
            )
            in_header = True
            continue
        if raw.startswith(b"diff --git "):
            current, in_header = None, True
            continue
        if hunk := _HUNK_HEADER.match(raw):
            line_no = int(hunk.group(1))
            in_header = False
            continue
        if raw.startswith(b"Binary files ") and raw.endswith(b" differ"):
            findings.append(
                Finding(kind="diff", status="info", detail="binary file changed", file=current)
            )
            continue
        if in_header and raw.startswith(b"+++ "):
            current = _side_path(raw, b"b/") or current
            continue
        if in_header and not raw.startswith(b"+"):
            continue
        if raw.startswith(b"+"):
            rule = find_secret(raw[1:])
            if rule is not None and (current, rule) not in reported:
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
