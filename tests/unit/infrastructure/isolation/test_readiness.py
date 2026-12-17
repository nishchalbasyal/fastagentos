import asyncio
import json
from dataclasses import dataclass

import pytest

import agentos.infrastructure.isolation as isolation
from agentos.infrastructure.isolation import DockerReadiness, DockerState, get_docker_readiness

_ENDPOINT = "unix:///Users/example/.docker/run/docker.sock"


@dataclass(frozen=True, slots=True)
class FakeCommandResult:
    returncode: int
    stdout: bytes
    stderr: bytes


class FakeDockerClient:
    def __init__(
        self,
        *,
        info: dict[str, str] | None = None,
        info_error: str | None = None,
        context_error: str | None = None,
    ) -> None:
        self.info = (
            info
            if info is not None
            else {
                "OperatingSystem": "Docker Desktop",
                "OSType": "linux",
            }
        )
        self.info_error = info_error
        self.context_error = context_error
        self.calls: list[tuple[str, ...]] = []

    async def run(self, *args: str) -> FakeCommandResult:
        self.calls.append(args)
        if args[:2] == ("context", "inspect"):
            if self.context_error is not None:
                raise FileNotFoundError(self.context_error)
            return FakeCommandResult(0, _ENDPOINT.encode(), b"")
        if self.info_error is not None:
            return FakeCommandResult(1, b"", self.info_error.encode())
        return FakeCommandResult(0, json.dumps(self.info).encode(), b"")


async def _get_readiness(client: FakeDockerClient) -> DockerReadiness:
    return await get_docker_readiness(client)


async def test_readiness_ready_uses_active_context_endpoint() -> None:
    client = FakeDockerClient()
    result = await _get_readiness(client)
    assert result.state is DockerState.READY
    assert result.engine_name == "Docker Desktop"
    assert result.endpoint == _ENDPOINT
    assert result.fix == "No action needed."
    assert client.calls == [
        ("context", "inspect", "--format", "{{.Endpoints.docker.Host}}"),
        ("info", "--format", "{{json .}}"),
    ]


async def test_readiness_not_installed_when_docker_binary_is_missing() -> None:
    result = await _get_readiness(FakeDockerClient(context_error="docker executable not found"))
    assert result.state is DockerState.NOT_INSTALLED
    assert result.engine_name is None
    assert result.endpoint is None
    assert result.fix


async def test_readiness_not_running_when_daemon_cannot_be_reached() -> None:
    result = await _get_readiness(
        FakeDockerClient(info_error="Cannot connect to the Docker daemon")
    )
    assert result.state is DockerState.NOT_RUNNING
    assert result.endpoint == _ENDPOINT
    assert result.fix


async def test_readiness_starting_only_when_cli_reports_starting() -> None:
    result = await _get_readiness(FakeDockerClient(info_error="Docker Desktop is starting"))
    assert result.state is DockerState.STARTING
    assert result.endpoint == _ENDPOINT
    assert result.fix


async def test_readiness_windows_containers_mode_is_not_ready() -> None:
    result = await _get_readiness(
        FakeDockerClient(info={"OperatingSystem": "Docker Desktop", "OSType": "windows"})
    )
    assert result.state is DockerState.WINDOWS_CONTAINERS
    assert result.endpoint == _ENDPOINT
    assert result.fix


async def test_readiness_reports_non_desktop_engine_as_unsupported() -> None:
    result = await _get_readiness(
        FakeDockerClient(info={"OperatingSystem": "Podman", "OSType": "linux"})
    )
    assert result.state is DockerState.NOT_RUNNING
    assert result.engine_name is not None
    assert "unsupported" in result.engine_name.lower()
    assert "Docker Desktop" in result.fix


async def test_readiness_timeout_does_not_hang(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolation, "_PROBE_TIMEOUT_SECONDS", 0.01)

    class SlowDockerClient:
        async def run(self, *args: str) -> FakeCommandResult:
            await asyncio.sleep(1)
            return FakeCommandResult(0, b"", b"")

    started = asyncio.get_running_loop().time()
    result = await isolation.get_docker_readiness(SlowDockerClient())
    elapsed = asyncio.get_running_loop().time() - started
    assert result.state is isolation.DockerState.NOT_RUNNING
    assert result.fix
    assert elapsed < 0.5
