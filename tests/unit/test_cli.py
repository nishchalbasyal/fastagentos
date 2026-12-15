from pathlib import Path
from typing import Any

import pytest

from agentos.cli import main


def test_serve_without_password_exits_2(
    clean_env: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    def _fail(*args: Any, **kwargs: Any) -> None:
        pytest.fail("uvicorn.run must not be called when configuration is invalid")

    monkeypatch.setattr("uvicorn.run", _fail)
    assert main(["serve"]) == 2
    err = capsys.readouterr().err
    assert "configuration error" in err
    assert "Traceback" not in err
    assert "scripts/init-env.sh" in err


@pytest.mark.parametrize("port", ["0", "65536", "abc"])
def test_serve_rejects_invalid_port(port: str) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["serve", "--port", port])
    assert excinfo.value.code == 2


def test_missing_subcommand_is_usage_error() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main([])
    assert excinfo.value.code == 2


def test_serve_with_malformed_database_url_exits_2_without_traceback(
    clean_env: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTOS_DATABASE_URL", "postgresql://u:p@ss:SECRETFRAG@localhost/db")

    def _fail(*args: Any, **kwargs: Any) -> None:
        pytest.fail("uvicorn.run must not be called when configuration is invalid")

    monkeypatch.setattr("uvicorn.run", _fail)
    assert main(["serve"]) == 2
    err = capsys.readouterr().err
    assert "configuration error" in err
    assert "Traceback" not in err
    assert "SECRETFRAG" not in err


def test_serve_binds_loopback_on_default_port(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    calls: list[dict[str, Any]] = []

    def _run(app: object, **kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr("uvicorn.run", _run)
    assert main(["serve"]) == 0
    assert calls == [{"host": "127.0.0.1", "port": 58780}]
