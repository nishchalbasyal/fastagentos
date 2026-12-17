"""Secret redaction for event payloads."""

import re
from collections.abc import Mapping
from typing import Final

from pydantic import JsonValue

REDACTED: Final = "[REDACTED]"

_SECRET_KEYS: Final = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "authorization",
        "cookie",
        "credentials",
        "private_key",
        "access_token",
        "refresh_token",
        "client_secret",
        "secret_key",
        "access_key",
        "passphrase",
        "pwd",
        "credential",
        "bearer",
        "jwt",
    }
)
_SECRET_SUFFIXES: Final = (
    "_password",
    "_secret",
    "_token",
    "_api_key",
    "_cookie",
    "_authorization",
    "_secret_key",
    "_access_key",
    "_private_key",
    "_passphrase",
    "_credential",
    "_credentials",
)
# Anthropic keys start with this; a string holding it anywhere is redacted whole.
_SECRET_VALUE_MARKER: Final = "sk-ant-"
# OpenAI API keys use `sk-` with optional account/project labels. Keep Anthropic's
# `sk-ant-` marker on its existing path.
_OPENAI_SECRET_VALUE: Final = re.compile(
    r"(?<![A-Za-z0-9_-])sk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,}"
)
# A lower-case letter or digit followed by an upper-case one is a camelCase word boundary.
_CAMEL_BOUNDARY: Final = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_SEPARATORS: Final = re.compile(r"[^a-z0-9]+")
# URL user-info: everything between `://` and the last `@` before the host ends
# (at `/`, `?`, `#` or whitespace), so an unencoded `@` in a password is covered too.
_URL_USER_INFO: Final = re.compile(r"://[^/?#\s]+@")
# `name=value` or `name: value` anywhere in a string: prose, a query string, JSON-like text.
# The value sits in a lookahead so a match never swallows the next assignment. A quoted value
# runs to its closing quote; a bare one may start with an HTTP auth scheme and ends at
# whitespace, `&`, `#`, `,`, `;`, a quote or `<>`.
_ASSIGNMENT: Final = re.compile(
    r"(?<![\w.-])(?P<name>[A-Za-z_][\w.-]*)[\"']?[ \t]*[:=][ \t]*"
    r"(?=\"(?P<double>[^\"]*)\"|'(?P<single>[^']*)'"
    r"|(?P<bare>(?:(?:Bearer|Basic|Token)[ \t]+)?[^\s&#,;\"'<>]+))"
)
# A bare `Bearer <credential>` or `Basic <credential>`; short words after "Basic" are prose.
_AUTH_SCHEME: Final = re.compile(r"\b(?P<scheme>Bearer|Basic)[ \t]+[A-Za-z0-9._~+/=-]{8,}")


def _normalize_key(key: str) -> str:
    """Spell any key as snake_case: `x-api-key`, `accessToken` → `x_api_key`, `access_token`."""
    return _SEPARATORS.sub("_", _CAMEL_BOUNDARY.sub("_", key).lower()).strip("_")


def _is_secret_key(key: str) -> bool:
    normalized = _normalize_key(key)
    return normalized in _SECRET_KEYS or normalized.endswith(_SECRET_SUFFIXES)


def _redact_assignments(value: str) -> str:
    pieces: list[str] = []
    copied_up_to = 0
    for match in _ASSIGNMENT.finditer(value):
        group = next(name for name in ("double", "single", "bare") if match[name] is not None)
        start, end = match.span(group)
        if start >= copied_up_to and _is_secret_key(match["name"]):
            pieces += [value[copied_up_to:start], REDACTED]
            copied_up_to = end
    return "".join(pieces) + value[copied_up_to:]


def _redact_value(value: JsonValue) -> JsonValue:
    if isinstance(value, dict):
        return redact(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str):
        if _SECRET_VALUE_MARKER in value or _OPENAI_SECRET_VALUE.search(value):
            return REDACTED
        value = _URL_USER_INFO.sub(f"://{REDACTED}@", value)
        value = _redact_assignments(value)
        return _AUTH_SCHEME.sub(rf"\g<scheme> {REDACTED}", value)
    return value


def redact(payload: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """Return a copy of the payload with secret values replaced by "[REDACTED]"."""
    return {
        key: REDACTED if _is_secret_key(key) else _redact_value(value)
        for key, value in payload.items()
    }
