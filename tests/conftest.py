import os

import pytest


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every POSTGRES_* and AGENTOS_* variable from the environment."""
    for name in list(os.environ):
        if name.startswith(("POSTGRES_", "AGENTOS_")):
            monkeypatch.delenv(name)
