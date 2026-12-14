import sys

import agentos


def test_version() -> None:
    assert agentos.__version__ == "0.1.0"


def test_runs_on_python_313() -> None:
    assert sys.version_info[:2] == (3, 13)
