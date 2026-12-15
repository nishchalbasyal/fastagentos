from pydantic import JsonValue

from agentos.infrastructure.events import redact


def test_redacts_nested_secrets_keeps_counts() -> None:
    p: dict[str, JsonValue] = {
        "api_key": "x",
        "nested": [{"session_token": "y"}],
        "tokens": 1200,
        "token_sha256": "ab",
        "note": "sk-ant-abc",
        "path": "src/a.ts",
    }
    assert redact(p) == {
        "api_key": "[REDACTED]",
        "nested": [{"session_token": "[REDACTED]"}],
        "tokens": 1200,
        "token_sha256": "ab",
        "note": "[REDACTED]",
        "path": "src/a.ts",
    }


def test_redacts_case_insensitively_and_whole_subtrees() -> None:
    p: dict[str, JsonValue] = {
        "Authorization": "Bearer z",
        "credentials": {"user": "u", "pw": "p"},
        "db_password": "pw",
        "list": ["ok", "sk-ant-zzz"],
    }
    assert redact(p) == {
        "Authorization": "[REDACTED]",
        "credentials": "[REDACTED]",
        "db_password": "[REDACTED]",
        "list": ["ok", "[REDACTED]"],
    }


def test_does_not_mutate_input() -> None:
    p: dict[str, JsonValue] = {"token": "t", "inner": {"secret": "s"}}
    redact(p)
    assert p == {"token": "t", "inner": {"secret": "s"}}
