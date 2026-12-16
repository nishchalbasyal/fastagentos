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
# A lower-case letter or digit followed by an upper-case one is a camelCase word boundary.
_CAMEL_BOUNDARY: Final = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_SEPARATORS: Final = re.compile(r"[^a-z0-9]+")
# URL user-info: everything between `://` and the last `@` before the host ends
# (at `/`, `?`, `#` or whitespace), so an unencoded `@` in a password is covered too.
_URL_USER_INFO: Final = re.compile(r"://[^/?#\s]+@")
# A query parameter `?name=value` or `&name=value`; the value ends at `&`, `#` or whitespace.
_QUERY_PARAMETER: Final = re.compile(r"(?P<lead>[?&](?P<name>[^=&#\s]+)=)[^&#\s]*")


def _normalize_key(key: str) -> str:
    """Spell any key as snake_case: `x-api-key`, `accessToken` → `x_api_key`, `access_token`."""
    return _SEPARATORS.sub("_", _CAMEL_BOUNDARY.sub("_", key).lower()).strip("_")


def _is_secret_key(key: str) -> bool:
    normalized = _normalize_key(key)
    return normalized in _SECRET_KEYS or normalized.endswith(_SECRET_SUFFIXES)


def _redact_query_parameter(match: re.Match[str]) -> str:
    if _is_secret_key(match["name"]):
        return match["lead"] + REDACTED
    return match[0]


def _redact_value(value: JsonValue) -> JsonValue:
    if isinstance(value, dict):
        return redact(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str):
        if _SECRET_VALUE_MARKER in value:
            return REDACTED
        without_user_info = _URL_USER_INFO.sub(f"://{REDACTED}@", value)
        return _QUERY_PARAMETER.sub(_redact_query_parameter, without_user_info)
    return value


def redact(payload: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """Return a copy of the payload with secret values replaced by "[REDACTED]"."""
    return {
        key: REDACTED if _is_secret_key(key) else _redact_value(value)
        for key, value in payload.items()
    }
