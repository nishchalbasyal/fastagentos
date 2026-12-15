import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_agentos_serve_reports_database_ok(migrated_db_url: str, tmp_path: Path) -> None:
    port = _free_port()
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("POSTGRES_", "AGENTOS_"))
    }
    env["AGENTOS_DATABASE_URL"] = migrated_db_url
    executable = Path(sys.executable).parent / "agentos"
    proc = subprocess.Popen([str(executable), "serve", "--port", str(port)], cwd=tmp_path, env=env)
    try:
        response: httpx.Response | None = None
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=3)
                break
            except httpx.TransportError:
                time.sleep(0.2)
        assert response is not None
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "database": "ok"}
    finally:
        proc.terminate()
        proc.wait(10)
