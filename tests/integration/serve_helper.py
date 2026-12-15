"""Start `agentos serve` in a subprocess for black-box tests."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def scrubbed_env(database_url: str) -> dict[str, str]:
    """The current environment minus POSTGRES_*, AGENTOS_* and libpq PG* names, plus the URL."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("POSTGRES_", "AGENTOS_", "PG"))
    }
    env["AGENTOS_DATABASE_URL"] = database_url
    return env


def _tail(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")[-4000:]


@contextmanager
def running_server(database_url: str, cwd: Path, *, startup_timeout: float = 15.0) -> Iterator[int]:
    """Run `agentos serve` against ``database_url`` and yield the port once it accepts TCP.

    The environment is stripped of POSTGRES_*, AGENTOS_* and PG* variables and the process runs
    in ``cwd``, so a developer's ``.env`` never applies. Fails with the captured output if
    the process exits early or never starts listening.
    """
    port = free_port()
    env = scrubbed_env(database_url)
    executable = Path(sys.executable).parent / "agentos"
    with tempfile.TemporaryDirectory() as log_dir:
        log = Path(log_dir) / "serve.log"
        with log.open("wb") as sink:
            proc = subprocess.Popen(
                [str(executable), "serve", "--port", str(port)],
                cwd=cwd,
                env=env,
                stdout=sink,
                stderr=subprocess.STDOUT,
            )
        try:
            deadline = time.monotonic() + startup_timeout
            while True:
                if proc.poll() is not None:
                    raise AssertionError(
                        f"agentos serve exited early with code {proc.returncode}:\n{_tail(log)}"
                    )
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=1):
                        break
                except OSError:
                    if time.monotonic() > deadline:
                        raise AssertionError(
                            f"agentos serve did not listen within {startup_timeout}s:\n{_tail(log)}"
                        ) from None
                    time.sleep(0.1)
            yield port
        finally:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(10)
