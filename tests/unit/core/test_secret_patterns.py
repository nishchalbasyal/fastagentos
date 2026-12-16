import pytest

from agentos.core.secret_patterns import SECRET_PATTERNS, find_secret

EXAMPLES = {
    b"key = 'sk-ant-api03-abc'": "credential",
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
