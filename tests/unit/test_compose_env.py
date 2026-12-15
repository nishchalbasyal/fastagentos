"""Guards for the configurable test compose project and port."""

import pytest

from tests.integration.compose_env import compose_project_name, db_port

PROJECT_VAR = "AGENTOS_TEST_COMPOSE_PROJECT"
PORT_VAR = "AGENTOS_TEST_DB_PORT"


def test_defaults_when_unset() -> None:
    assert compose_project_name({}) == "agentos-test"
    assert db_port({}) == "55440"


@pytest.mark.parametrize(
    "value",
    [
        "agentos-test",
        "agentos-test-m22",
        "agentos-test-m23",
        "agentos-test-m24",
        "agentos-test-0",
        "agentos-test-a_b-c",
    ],
)
def test_project_accepts(value: str) -> None:
    assert compose_project_name({PROJECT_VAR: value}) == value


@pytest.mark.parametrize(
    "value",
    [
        "agentos",
        "agentos-testx",
        "Agentos-test",
        "",
        " ",
        " agentos-test",
        "agentos-test ",
        "agentos-test-",
        "agentos-test--x",
        "agentos-test-_x",
        "agentos-test-M22",
        "agentos-test-m22\n",
        "agentos-verify",
        "x-agentos-test",
    ],
)
def test_project_rejects(value: str) -> None:
    with pytest.raises(ValueError, match=PROJECT_VAR) as info:
        compose_project_name({PROJECT_VAR: value})
    assert "agentos-test" in str(info.value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("55440", "55440"),
        ("55441", "55441"),
        ("55442", "55442"),
        ("55443", "55443"),
        ("1024", "1024"),
        ("65535", "65535"),
    ],
)
def test_port_accepts(value: str, expected: str) -> None:
    assert db_port({PORT_VAR: value}) == expected


@pytest.mark.parametrize(
    "value",
    ["55432", "1023", "65536", "0", "80", "abc", "", " ", "-1", "55 441", "5544\n", "5e4", "٥٥٤٤١"],
)
def test_port_rejects(value: str) -> None:
    with pytest.raises(ValueError, match=PORT_VAR):
        db_port({PORT_VAR: value})
