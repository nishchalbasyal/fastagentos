import pytest

from agentos.core.secret_patterns import SECRET_PATTERNS, find_secret

EXAMPLES = {
    b"key = 'sk-ant-api03-abc'": "credential",
    b"key = 'sk-" + b"A" * 48 + b"'": "credential",
    b"key = 'sk-proj-" + b"A" * 48 + b"'": "credential",
    b"key = 'sk-svcacct-" + b"A" * 48 + b"'": "credential",
    b"key = 'sk-admin-" + b"A" * 48 + b"'": "credential",
    b"-----BEGIN RSA PRIVATE KEY-----": "private key",
    b"aws AKIAABCDEFGHIJKLMNOP": "credential",
    b"ghp_" + b"a" * 36: "token",
    b"xoxb-123-456": "token",
}


@pytest.mark.parametrize(("text", "rule"), EXAMPLES.items())
def test_each_secret_rule_matches_its_example(text: bytes, rule: str) -> None:
    assert find_secret(text) == rule


def test_ordinary_code_paths_and_emails_are_not_secrets() -> None:
    assert find_secret(b"open('/home/me/x'); mail('dev@example.com')") is None
    assert {rule for rule, _ in SECRET_PATTERNS} == {"credential", "private key", "token"}


@pytest.mark.parametrize(
    "text",
    [
        b"agentos/remove/task-dda2c606cea0",
        b"risk-free plan",
        b"desk-top",
        b"fix the task-runner",
        b"sk-short",
    ],
)
def test_openai_pattern_does_not_match_short_or_ordinary_text(text: bytes) -> None:
    assert find_secret(text) is None
