"""Docker readiness discovery for the host backend."""

import asyncio
import json
from asyncio.subprocess import PIPE
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class DockerState(StrEnum):
    READY = "ready"
    NOT_INSTALLED = "not installed"
    NOT_RUNNING = "not running"
    STARTING = "starting"
    WINDOWS_CONTAINERS = "Windows-containers mode"


@dataclass(frozen=True, slots=True)
class DockerReadiness:
    state: DockerState
    engine_name: str | None
    endpoint: str | None
    fix: str


@dataclass(frozen=True, slots=True)
class _CompletedDockerCommand:
    returncode: int
    stdout: bytes
    stderr: bytes


class _DockerCommandResult(Protocol):
    @property
    def returncode(self) -> int: ...

    @property
    def stdout(self) -> bytes: ...

    @property
    def stderr(self) -> bytes: ...


class _DockerProbe(Protocol):
    async def run(self, *args: str) -> _DockerCommandResult: ...


class _SubprocessDockerProbe:
    async def run(self, *args: str) -> _CompletedDockerCommand:
        process = await asyncio.create_subprocess_exec("docker", *args, stdout=PIPE, stderr=PIPE)
        try:
            stdout, stderr = await process.communicate()
        except asyncio.CancelledError:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
            await process.communicate()
            raise
        if process.returncode is None:
            raise RuntimeError("Docker CLI process ended without an exit status.")
        return _CompletedDockerCommand(
            returncode=process.returncode,
            stdout=stdout or b"",
            stderr=stderr or b"",
        )


_FIXES = {
    DockerState.READY: "No action needed.",
    DockerState.NOT_INSTALLED: "Install Docker Desktop and ensure its docker CLI is on PATH.",
    DockerState.NOT_RUNNING: "Start Docker Desktop and wait for its daemon to respond.",
    DockerState.STARTING: (
        "Wait for Docker Desktop to finish starting, then run `agentos doctor` again."
    ),
    DockerState.WINDOWS_CONTAINERS: "Switch Docker Desktop to Linux containers mode.",
}
_PROBE_TIMEOUT_SECONDS = 1.0
_STARTING_MESSAGES = (
    "docker desktop is starting",
    "docker daemon is starting",
    "starting up",
)


def _failure(message: str, *, endpoint: str | None = None) -> DockerReadiness:
    if any(marker in message.casefold() for marker in _STARTING_MESSAGES):
        state = DockerState.STARTING
    else:
        state = DockerState.NOT_RUNNING
    return DockerReadiness(
        state=state,
        engine_name="Docker Desktop" if endpoint else None,
        endpoint=endpoint,
        fix=_FIXES[state],
    )


async def get_docker_readiness(probe: _DockerProbe | None = None) -> DockerReadiness:
    """Report Docker Desktop readiness using the active Docker CLI context.

    Only explicit Docker CLI error messages containing a starting phrase produce
    ``starting``. A timeout or any other daemon error is ``not running``; process
    state and endpoint-path heuristics are not used to distinguish these states.
    """
    docker_probe = probe or _SubprocessDockerProbe()
    endpoint: str | None = None
    try:
        async with asyncio.timeout(_PROBE_TIMEOUT_SECONDS):
            context = await docker_probe.run(
                "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
            )
            if context.returncode != 0:
                return _failure(context.stderr.decode(errors="replace"))
            endpoint = context.stdout.decode(errors="replace").strip()
            if not endpoint:
                return _failure("Docker context did not report an endpoint.")

            info_result = await docker_probe.run("info", "--format", "{{json .}}")
            if info_result.returncode != 0:
                return _failure(info_result.stderr.decode(errors="replace"), endpoint=endpoint)
            info = json.loads(info_result.stdout)
    except FileNotFoundError:
        return DockerReadiness(
            state=DockerState.NOT_INSTALLED,
            engine_name=None,
            endpoint=None,
            fix=_FIXES[DockerState.NOT_INSTALLED],
        )
    except TimeoutError:
        return _failure("Docker CLI probe timed out.", endpoint=endpoint)

    if not isinstance(info, dict):
        raise ValueError("Docker CLI returned unexpected server information.")
    operating_system = info.get("OperatingSystem")
    os_type = info.get("OSType")
    if not isinstance(operating_system, str):
        operating_system = "Unknown engine"
    if operating_system.casefold() != "docker desktop":
        engine_name = f"{operating_system} (unsupported)"
        return DockerReadiness(
            state=DockerState.NOT_RUNNING,
            engine_name=engine_name,
            endpoint=endpoint,
            fix=f"Unsupported engine {operating_system}; use Docker Desktop.",
        )
    if not isinstance(os_type, str):
        return DockerReadiness(
            state=DockerState.NOT_RUNNING,
            engine_name="Docker Desktop",
            endpoint=endpoint,
            fix="Use Docker Desktop in Linux-containers mode.",
        )
    if os_type.casefold() == "windows":
        state = DockerState.WINDOWS_CONTAINERS
    elif os_type.casefold() == "linux":
        state = DockerState.READY
    else:
        return DockerReadiness(
            state=DockerState.NOT_RUNNING,
            engine_name="Docker Desktop",
            endpoint=endpoint,
            fix="Use Docker Desktop in Linux-containers mode.",
        )
    return DockerReadiness(
        state=state,
        engine_name="Docker Desktop",
        endpoint=endpoint,
        fix=_FIXES[state],
    )


__all__ = ["DockerReadiness", "DockerState", "get_docker_readiness"]
