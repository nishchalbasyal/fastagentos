"""Mutation test: each import-linter contract must fire on a deliberate violation."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_SRC = REPO_ROOT / "backend" / "agentos"
CONFIG = REPO_ROOT / "pyproject.toml"


@pytest.mark.parametrize(
    ("path", "source", "expect_ok"),
    [
        (None, None, True),  # the real tree is clean
        ("core/_probe.py", "import agentos.api", False),
        ("infrastructure/_probe.py", "import agentos.cli", False),
        ("api/_probe.py", "import claude_agent_sdk", False),
        ("infrastructure/runtime/claude/_probe.py", "import claude_agent_sdk", True),
        ("infrastructure/storage/_probe.py", "import docker", False),
    ],
)
def test_import_rules(
    tmp_path: Path, path: str | None, source: str | None, expect_ok: bool
) -> None:
    package = tmp_path / "agentos"
    shutil.copytree(PACKAGE_SRC, package, ignore=shutil.ignore_patterns("__pycache__"))
    if path is not None and source is not None:
        probe = package / path
        directory = probe.parent
        while directory != package:
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "__init__.py").touch()
            directory = directory.parent
        probe.write_text(source + "\n")

    lint_imports = Path(sys.executable).parent / "lint-imports"
    result = subprocess.run(
        [str(lint_imports), str(CONFIG)],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    assert (result.returncode == 0) is expect_ok, (
        f"expected ok={expect_ok}, exit code {result.returncode}\n{output}"
    )
