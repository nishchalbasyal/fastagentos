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


LAYERS = "Layers point downward; core imports none of the layers above it"
SDK = "Only infrastructure.runtime.claude imports claude_agent_sdk"
DOCKER = "Only infrastructure.isolation talks to Docker"


@pytest.mark.parametrize(
    ("path", "source", "broken", "extra_package"),
    [
        (None, None, None, None),  # the real tree is clean
        ("core/_probe.py", "import agentos.api", LAYERS, None),
        ("infrastructure/_probe.py", "import agentos.cli", LAYERS, None),
        # A future runner package may import core only; core must not import it.
        ("core/_probe.py", "import agentos.runner", LAYERS, "runner"),
        ("runner/_probe.py", "import agentos.core", None, "runner"),
        ("runner/_probe.py", "import agentos.infrastructure", LAYERS, "runner"),
        ("api/_probe.py", "import claude_agent_sdk", SDK, None),
        ("infrastructure/runtime/claude/_probe.py", "import claude_agent_sdk", None, None),
        ("infrastructure/storage/_probe.py", "import docker", DOCKER, None),
    ],
)
def test_import_rules(
    tmp_path: Path,
    path: str | None,
    source: str | None,
    broken: str | None,
    extra_package: str | None,
) -> None:
    package = tmp_path / "agentos"
    shutil.copytree(PACKAGE_SRC, package, ignore=shutil.ignore_patterns("__pycache__"))
    if extra_package is not None:
        (package / extra_package).mkdir()
        (package / extra_package / "__init__.py").touch()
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
    assert (result.returncode == 0) is (broken is None), (
        f"expected broken={broken}, exit code {result.returncode}\n{output}"
    )
    if broken is not None:
        assert f"{broken} BROKEN" in output, output
        for other in {LAYERS, SDK, DOCKER} - {broken}:
            assert f"{other} BROKEN" not in output, output
