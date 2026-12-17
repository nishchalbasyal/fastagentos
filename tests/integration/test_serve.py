import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

from tests.integration.serve_helper import free_port, running_server

_DOCKER_STATES = {
    "ready",
    "not installed",
    "not running",
    "starting",
    "Windows-containers mode",
}


def _assert_health(response: httpx.Response, database: str) -> None:
    body = response.json()
    docker = body["docker"]
    assert body["database"] == database
    assert docker["state"] in _DOCKER_STATES
    assert set(docker) == {"state", "engine_name", "endpoint", "fix"}
    assert docker["fix"]
    ready = database == "ok" and docker["state"] == "ready"
    assert body["status"] == ("ok" if ready else "error")
    assert response.status_code == (200 if ready else 503)


def _get_health(port: int) -> tuple[httpx.Response, float]:
    started = time.monotonic()
    response = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=10)
    return response, time.monotonic() - started


def test_agentos_serve_reports_database_ok(migrated_db_url: str, tmp_path: Path) -> None:
    with running_server(migrated_db_url, tmp_path) as port:
        response, _ = _get_health(port)
    _assert_health(response, "ok")


def test_serve_starts_and_reports_503_when_database_port_is_closed(tmp_path: Path) -> None:
    url = f"postgresql+psycopg://u:p@127.0.0.1:{free_port()}/db"
    with running_server(url, tmp_path) as port:
        response, elapsed = _get_health(port)
    _assert_health(response, "unavailable")
    assert elapsed < 3


@contextmanager
def _silent_server() -> Iterator[int]:
    """A local TCP server that accepts connections and never answers."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    held: list[socket.socket] = []

    def accept_forever() -> None:
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            held.append(connection)

    thread = threading.Thread(target=accept_forever, daemon=True)
    thread.start()
    try:
        yield int(listener.getsockname()[1])
    finally:
        listener.close()
        for connection in held:
            connection.close()
        thread.join(5)


def test_serve_reports_503_within_3s_when_database_hangs(tmp_path: Path) -> None:
    with _silent_server() as db_port:
        url = f"postgresql+psycopg://u:p@127.0.0.1:{db_port}/db"
        with running_server(url, tmp_path) as port:
            response, elapsed = _get_health(port)
    _assert_health(response, "unavailable")
    assert elapsed < 3
