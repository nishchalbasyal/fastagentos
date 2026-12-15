import os

import pytest


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every POSTGRES_* and AGENTOS_* variable, and the libpq redirecting ones."""
    for name in list(os.environ):
        if name.startswith(("POSTGRES_", "AGENTOS_")):
            monkeypatch.delenv(name)
    # libpq variables that redirect the connection; Settings.database_url() refuses them.
    for name in ("PGHOST", "PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"):
        monkeypatch.delenv(name, raising=False)
