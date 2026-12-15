"""Validated compose project name and port for the isolated test database.

The project-name guard is what stops a test teardown (`down -v`) from ever
targeting the developer database, whose compose project is `agentos`.
"""

import re
from collections.abc import Mapping

_PROJECT_VAR = "AGENTOS_TEST_COMPOSE_PROJECT"
_PORT_VAR = "AGENTOS_TEST_DB_PORT"
_DEFAULT_PROJECT = "agentos-test"
_DEFAULT_PORT = "55440"
_DEVELOPER_PORT = 55432
_PROJECT_PATTERN = re.compile(r"agentos-test(?:-[a-z0-9][a-z0-9_-]*)?")
_DIGITS = re.compile(r"[0-9]+")


def compose_project_name(env: Mapping[str, str]) -> str:
    """Return the test compose project, refusing anything but agentos-test[-suffix]."""
    value = env.get(_PROJECT_VAR, _DEFAULT_PROJECT)
    if _PROJECT_PATTERN.fullmatch(value) is None:
        raise ValueError(
            f"{_PROJECT_VAR} must be 'agentos-test' or 'agentos-test-' followed by "
            "[a-z0-9][a-z0-9_-]*; refusing to use it."
        )
    return value


def db_port(env: Mapping[str, str]) -> str:
    """Return the test database port (1024-65535, never the developer port 55432)."""
    value = env.get(_PORT_VAR, _DEFAULT_PORT)
    if (
        _DIGITS.fullmatch(value) is None
        or not 1024 <= int(value) <= 65535
        or int(value) == _DEVELOPER_PORT
    ):
        raise ValueError(
            f"{_PORT_VAR} must be a decimal port from 1024 to 65535 and not {_DEVELOPER_PORT}."
        )
    return value
