"""Secret redaction for event payloads."""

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
    }
)
_SECRET_SUFFIXES: Final = ("_password", "_secret", "_token", "_api_key")
_SECRET_VALUE_PREFIX: Final = "sk-ant-"


def _is_secret_key(key: str) -> bool:
    lowered = key.lower()
    return lowered in _SECRET_KEYS or lowered.endswith(_SECRET_SUFFIXES)


def _redact_value(value: JsonValue) -> JsonValue:
    if isinstance(value, dict):
        return redact(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str) and value.startswith(_SECRET_VALUE_PREFIX):
        return REDACTED
    return value


def redact(payload: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """Return a copy of the payload with secret values replaced by "[REDACTED]"."""
    return {
        key: REDACTED if _is_secret_key(key) else _redact_value(value)
        for key, value in payload.items()
    }
