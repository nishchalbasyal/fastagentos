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
        info_output: bytes | None = None,
        info_error: str | None = None,
        info_exception: OSError | None = None,
        context_error: str | None = None,
        context_exception: OSError | None = None,
    ) -> None:
        self.info = (
            info
            if info is not None
            else {
                "OperatingSystem": "Docker Desktop",
                "OSType": "linux",
            }
        )
        self.info_output = info_output
        self.info_error = info_error
        self.info_exception = info_exception
        self.context_error = context_error
        self.context_exception = context_exception
        self.calls: list[tuple[str, ...]] = []

    async def run(self, *args: str) -> FakeCommandResult:
        self.calls.append(args)
        if args[:2] == ("context", "inspect"):
            if self.context_error is not None:
                raise FileNotFoundError(self.context_error)
            if self.context_exception is not None:
                raise self.context_exception
            return FakeCommandResult(0, _ENDPOINT.encode(), b"")
        if self.info_exception is not None:
            raise self.info_exception
        if self.info_error is not None:
            return FakeCommandResult(1, b"", self.info_error.encode())
        output = (
            self.info_output if self.info_output is not None else json.dumps(self.info).encode()
        )
        return FakeCommandResult(0, output, b"")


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
    assert result.engine_name is None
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
    class SlowDockerClient:
        async def run(self, *args: str) -> FakeCommandResult:
            await asyncio.sleep(1)
            return FakeCommandResult(0, b"", b"")

    started = asyncio.get_running_loop().time()
    result = await isolation.get_docker_readiness(SlowDockerClient(), timeout_s=0.01)
    elapsed = asyncio.get_running_loop().time() - started
    assert result.state is DockerState.NOT_RUNNING
    assert "did not answer in time" in result.fix
    assert "retry" in result.fix.lower()
    assert elapsed < 0.5


async def test_info_timeout_has_no_guessed_engine_name() -> None:
    class SlowInfoClient(FakeDockerClient):
        async def run(self, *args: str) -> FakeCommandResult:
            if args[:1] == ("info",):
                await asyncio.sleep(1)
            return await super().run(*args)

    result = await get_docker_readiness(SlowInfoClient(), timeout_s=0.01)
    assert result.state is DockerState.NOT_RUNNING
    assert result.engine_name is None
    assert result.endpoint == _ENDPOINT
    assert "did not answer in time" in result.fix


async def test_readiness_timeout_parameter_allows_slow_but_successful_probe() -> None:
    class SlowDockerClient(FakeDockerClient):
        async def run(self, *args: str) -> FakeCommandResult:
            await asyncio.sleep(0.03)
            return await super().run(*args)

    result = await get_docker_readiness(SlowDockerClient(), timeout_s=0.1)
    assert result.state is DockerState.READY


@pytest.mark.parametrize("output", [b"{invalid", b"[]", b"null", b'"text"'])
async def test_invalid_info_json_returns_not_running_without_exception_text(output: bytes) -> None:
    result = await get_docker_readiness(FakeDockerClient(info_output=output))
    assert result.state is DockerState.NOT_RUNNING
    assert result.engine_name is None
    assert result.fix
    assert "jsondecodeerror" not in result.fix.lower()
    assert "expecting property name" not in result.fix.lower()
    assert "\n" not in result.fix


async def test_info_oserror_returns_not_running_without_exception_text() -> None:
    result = await get_docker_readiness(
        FakeDockerClient(info_exception=PermissionError("private raw error"))
    )
    assert result.state is DockerState.NOT_RUNNING
    assert result.engine_name is None
    assert result.endpoint == _ENDPOINT
    assert result.fix
    assert "private raw error" not in result.fix


async def test_context_oserror_returns_not_running_without_exception_text() -> None:
    result = await get_docker_readiness(
        FakeDockerClient(context_exception=PermissionError("private raw error"))
    )
    assert result.state is DockerState.NOT_RUNNING
    assert result.engine_name is None
    assert result.endpoint is None
    assert result.fix
    assert "private raw error" not in result.fix
