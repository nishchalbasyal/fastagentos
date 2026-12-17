from pathlib import Path
from typing import Any

import pytest

import agentos.cli
from agentos.cli import main
from agentos.infrastructure.isolation import DockerReadiness, DockerState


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


def test_doctor_prints_readiness_and_exits_nonzero_when_not_ready(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def _readiness(*, timeout_s: float) -> DockerReadiness:
        assert timeout_s == 10
        return DockerReadiness(
            state=DockerState.NOT_RUNNING,
            engine_name=None,
            endpoint=None,
            fix="Start Docker Desktop.",
        )

    monkeypatch.setattr(agentos.cli, "get_docker_readiness", _readiness, raising=False)
    assert main(["doctor"]) == 1
    output = capsys.readouterr().out
    assert "not running" in output
    assert "Start Docker Desktop." in output


def test_doctor_exits_zero_when_docker_is_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _readiness(*, timeout_s: float) -> DockerReadiness:
        assert timeout_s == 10
        return DockerReadiness(
            state=DockerState.READY,
            engine_name="Docker Desktop",
            endpoint="npipe:////./pipe/docker_engine",
            fix="No action needed.",
        )

    monkeypatch.setattr(agentos.cli, "get_docker_readiness", _readiness, raising=False)
    assert main(["doctor"]) == 0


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
