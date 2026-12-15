"""verify-foundation.sh must validate its overrides before any docker call."""

import os
import subprocess
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "verify-foundation.sh"


def _run(tmp_path: Path, extra: dict[str, str]) -> tuple[subprocess.CompletedProcess[str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    fake = bin_dir / "docker"
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\nexit 1\n', encoding="utf-8")
    fake.chmod(0o755)
    env = {
        "PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": str(tmp_path),
        **extra,
    }
    result = subprocess.run(
        ["bash", str(_SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result, log


@pytest.mark.parametrize("value", ["agentos", "agentos-verifyx", "agentos-verify-"])
def test_bad_project_exits_2_without_docker(tmp_path: Path, value: str) -> None:
    result, log = _run(tmp_path, {"AGENTOS_VERIFY_COMPOSE_PROJECT": value})
    assert result.returncode == 2
    assert "AGENTOS_VERIFY_COMPOSE_PROJECT" in result.stderr
    assert not log.exists() or log.read_text(encoding="utf-8") == ""


@pytest.mark.parametrize("value", ["55432", "80", "abc"])
def test_bad_port_exits_2_without_docker(tmp_path: Path, value: str) -> None:
    result, log = _run(tmp_path, {"AGENTOS_VERIFY_DB_PORT": value})
    assert result.returncode == 2
    assert "AGENTOS_VERIFY_DB_PORT" in result.stderr
    assert not log.exists() or log.read_text(encoding="utf-8") == ""
