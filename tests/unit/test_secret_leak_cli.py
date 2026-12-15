"""A malformed database URL must never put its password on the terminal.

Runs the real entry points as subprocesses. Validation fails before any connection, so
no Docker and no network are needed.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from tests.integration.serve_helper import scrubbed_env

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BIN = Path(sys.executable).parent
_URL_ERROR = "not a valid URL"

_VECTORS = [
    ("postgresql://u:SECRET@FRAGq7@db.example.com/db?sslmode=require", ("FRAGq7",)),
    ("postgresql://u:SECRET@FRAGq7/AGq7@db.example.com/db?sslmode=require", ("FRAGq7", "AGq7")),
    ("postgresql://u:SECRET@FRAGq7?x@db.example.com/db&sslmode=require", ("FRAGq7",)),
    ("postgresql://u:SECRET@/db?host=FRAGq7@db.example.com&sslmode=require", ("FRAGq7",)),
    ("postgresql://u:SECRET@/db?hostaddr=FRAGq7@203.0.113.7&sslmode=require", ("FRAGq7",)),
    ("postgresql://us/er:SECRET@FRAGq7.example.com/db?sslmode=require", ("FRAGq7",)),
]
_ALEMBIC = ["-c", str(_REPO_ROOT / "alembic.ini")]
_COMMANDS = {
    "serve": ["agentos", "serve"],
    "upgrade": ["alembic", *_ALEMBIC, "upgrade", "head"],
    "current": ["alembic", *_ALEMBIC, "current"],
    "offline-sql": ["alembic", *_ALEMBIC, "upgrade", "head", "--sql"],
}


@pytest.mark.parametrize("command", _COMMANDS)
@pytest.mark.parametrize(("url", "fragments"), _VECTORS)
def test_malformed_url_never_reaches_terminal(
    tmp_path: Path, command: str, url: str, fragments: tuple[str, ...]
) -> None:
    argv = _COMMANDS[command]
    result = subprocess.run(
        [str(_BIN / argv[0]), *argv[1:]],
        cwd=tmp_path,
        env=scrubbed_env(url),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Traceback" not in output
    assert _URL_ERROR in output
    for fragment in ("SECRET", *fragments, "example.com"):
        assert fragment not in output


_ASCII_ERROR = "may contain only printable ASCII characters"
_NON_ASCII_VECTORS = [
    "postgresql://u:SECRETq7%C3%A0tailq7@127.0.0.1:55432/db",
    "postgresql://u:SECRETq7\u00e0tailq7@127.0.0.1:55432/db",
]


def _run(argv: list[str], tmp_path: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(_BIN / argv[0]), *argv[1:]],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize("command", _COMMANDS)
@pytest.mark.parametrize("url", _NON_ASCII_VECTORS)
def test_non_ascii_url_password_never_reaches_terminal(
    tmp_path: Path, command: str, url: str
) -> None:
    result = _run(_COMMANDS[command], tmp_path, scrubbed_env(url))
    output = result.stdout + result.stderr
    assert result.returncode == (2 if command == "serve" else result.returncode) != 0
    assert "Traceback" not in output
    assert _ASCII_ERROR in output
    for fragment in ("SECRETq7", "tailq7", "\u00e0"):
        assert fragment not in output


@pytest.mark.parametrize("command", _COMMANDS)
def test_non_ascii_composed_password_never_reaches_terminal(tmp_path: Path, command: str) -> None:
    env = scrubbed_env("postgresql://u:p@127.0.0.1/db")
    del env["AGENTOS_DATABASE_URL"]
    env["POSTGRES_PASSWORD"] = "SECRETq7\u00e0tailq7"
    result = _run(_COMMANDS[command], tmp_path, env)
    output = result.stdout + result.stderr
    assert result.returncode == (2 if command == "serve" else result.returncode) != 0
    assert "Traceback" not in output
    assert "POSTGRES_PASSWORD" in output
    for fragment in ("SECRETq7", "tailq7", "\u00e0"):
        assert fragment not in output
