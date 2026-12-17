"""Rules for likely secrets, shared by the package checks and the Feedback Agent."""

import re

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[bytes]], ...] = (
    ("credential", re.compile(rb"sk-ant-")),
    (
        "credential",
        re.compile(
            rb"(?<![A-Za-z0-9_-])sk-(?!ant-)"
            rb"(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,}"
        ),
    ),
    ("private key", re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("credential", re.compile(rb"AKIA[0-9A-Z]{16}")),
    ("token", re.compile(rb"gh[pousr]_[A-Za-z0-9]{36,}")),
    ("token", re.compile(rb"xox[baprs]-")),
)


def find_secret(content: bytes) -> str | None:
    """Return the name of the first rule `content` matches, never the matched text."""
    for rule, pattern in SECRET_PATTERNS:
        if pattern.search(content):
            return rule
    return None
