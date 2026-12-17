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


def test_redacts_hyphenated_and_camel_case_secret_keys() -> None:
    p: dict[str, JsonValue] = {
        "x-api-key": "k1",
        "set-cookie": "sid=abc",
        "accessToken": "t1",
        "clientSecret": "s1",
        "Proxy-Authorization": "Basic abc",
        "tokens": 1200,
        "token_count": 7,
        "token_sha256": "ab",
        "inputTokens": 12,
    }
    assert redact(p) == {
        "x-api-key": "[REDACTED]",
        "set-cookie": "[REDACTED]",
        "accessToken": "[REDACTED]",
        "clientSecret": "[REDACTED]",
        "Proxy-Authorization": "[REDACTED]",
        "tokens": 1200,
        "token_count": 7,
        "token_sha256": "ab",
        "inputTokens": 12,
    }


def test_redacts_other_common_secret_key_names() -> None:
    secret_keys = [
        "secret_key",
        "secretKey",
        "accessKey",
        "AWS_SECRET_ACCESS_KEY",
        "clientSecretKey",
        "passphrase",
        "ssh_passphrase",
        "pwd",
        "credential",
        "aws_credentials",
        "bearer",
        "jwt",
    ]
    p: dict[str, JsonValue] = {key: "value" for key in secret_keys}
    p |= {"primary_key": "id", "sort_key": "name", "credential_count": 2}
    assert redact(p) == {key: "[REDACTED]" for key in secret_keys} | {
        "primary_key": "id",
        "sort_key": "name",
        "credential_count": 2,
    }


def test_redacts_sdk_secret_marker_anywhere_in_string() -> None:
    p: dict[str, JsonValue] = {
        "note": "prefix sk-ant-secret-value suffix",
        "nested": {"detail": "the key was sk-ant-abc, sorry"},
        "list": ["fine", "x sk-ant-y"],
        "plain": "no secret here: sk ant",
    }
    assert redact(p) == {
        "note": "[REDACTED]",
        "nested": {"detail": "[REDACTED]"},
        "list": ["fine", "[REDACTED]"],
        "plain": "no secret here: sk ant",
    }


def test_redacts_openai_key_formats_and_preserves_anthropic_matching() -> None:
    keys: list[JsonValue] = [
        "key=sk-" + "A" * 48,
        '"sk-proj-' + "B" * 48 + '"',
        "Bearer sk-svcacct-" + "C" * 40,
        "sk-" + "A" * 48,
        "sk-proj-" + "B" * 48,
        "sk-svcacct-" + "C" * 48,
        "sk-admin-" + "D" * 48,
    ]
    anthropic_key = "sk-ant-api03-" + "E" * 40
    payload: dict[str, JsonValue] = {
        "openai": keys,
        "anthropic": anthropic_key,
    }
    assert redact(payload) == {
        "openai": ["[REDACTED]"] * len(keys),
        "anthropic": "[REDACTED]",
    }


def test_does_not_redact_short_openai_like_text_or_ordinary_words() -> None:
    values = [
        "agentos/remove/task-dda2c606cea0",
        "risk-free plan",
        "desk-top",
        "fix the task-runner",
        "sk-short",
    ]
    payload: dict[str, JsonValue] = {f"value_{i}": value for i, value in enumerate(values)}
    assert redact(payload) == payload


def test_redacts_secrets_assigned_inside_prose() -> None:
    p: dict[str, JsonValue] = {
        "log": "login failed: password=hunter2 for alice",
        "header": "sent Authorization: Bearer abc.def-123 upstream",
        "json": 'body {"api_key": "k-123", "tokens": 5}',
        "env": "set AWS_SECRET_ACCESS_KEY=abc/def+ghi and retried",
        "bare": "retry with Bearer eyJhbGciOiJIUzI1NiJ9.e30.sig",
        "plain": "password reset requested; tokens: 1200, token_count=5, ratio=3:2",
        "prose": "Basic setup done",
        "quoted": "config passwd = \"two words\" and secret: 'a b c' end",
    }
    assert redact(p) == {
        "log": "login failed: password=[REDACTED] for alice",
        "header": "sent Authorization: [REDACTED] upstream",
        "json": 'body {"api_key": "[REDACTED]", "tokens": 5}',
        "env": "set AWS_SECRET_ACCESS_KEY=[REDACTED] and retried",
        "bare": "retry with Bearer [REDACTED]",
        "plain": "password reset requested; tokens: 1200, token_count=5, ratio=3:2",
        "prose": "Basic setup done",
        "quoted": "config passwd = \"[REDACTED]\" and secret: '[REDACTED]' end",
    }


def test_redacts_url_user_info_without_changing_url() -> None:
    p: dict[str, JsonValue] = {
        "url": "https://alice:secret@example.com/path?q=ok",
        "db": ["postgresql+psycopg://agentos:pw@127.0.0.1:5432/agentos"],
    }
    assert redact(p) == {
        "url": "https://[REDACTED]@example.com/path?q=ok",
        "db": ["postgresql+psycopg://[REDACTED]@127.0.0.1:5432/agentos"],
    }


def test_redacts_url_credentials_embedded_in_prose() -> None:
    p: dict[str, JsonValue] = {
        "msg": "see https://alice:p%40ss@example.com/a",
        "two": "a http://u:p@h1/x and ftp://v@h2 done",
    }
    assert redact(p) == {
        "msg": "see https://[REDACTED]@example.com/a",
        "two": "a http://[REDACTED]@h1/x and ftp://[REDACTED]@h2 done",
    }


def test_redacts_secret_query_parameters() -> None:
    p: dict[str, JsonValue] = {
        "cb": "https://example.com/cb?code=1&access_token=abc&state=x#top",
        "msg": "GET /v1?apiKey=k1 failed; retry /v1?token_count=5",
    }
    assert redact(p) == {
        "cb": "https://example.com/cb?code=1&access_token=[REDACTED]&state=x#top",
        "msg": "GET /v1?apiKey=[REDACTED] failed; retry /v1?token_count=5",
    }


def test_leaves_urls_and_addresses_without_credentials_unchanged() -> None:
    p: dict[str, JsonValue] = {
        "url": "https://example.com/path?q=ok#frag",
        "mail": "write to bob@example.com about https://example.com",
        "at_in_path": "https://example.com/users/@alice?ref=a@b",
    }
    assert redact(p) == p


def test_does_not_mutate_input() -> None:
    p: dict[str, JsonValue] = {"token": "t", "inner": {"secret": "s"}}
    redact(p)
    assert p == {"token": "t", "inner": {"secret": "s"}}
