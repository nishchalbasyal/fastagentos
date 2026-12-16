import os
import shutil
import subprocess
import time
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "probe-sdk-container.sh"


def _run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _base_env(tmp_path: Path) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"AGENTOS_PROBE_SDK_CONTAINER", "ANTHROPIC_API_KEY"}
    }
    env["TMPDIR"] = str(tmp_path)
    return env


def test_probe_does_nothing_without_its_gate(tmp_path: Path) -> None:
    done = _run(_base_env(tmp_path))

    assert done.returncode == 0
    assert done.stdout.startswith("SKIP:")
    assert list(tmp_path.iterdir()) == []


def test_probe_without_docker_fails_clearly_and_cleans_up(tmp_path: Path) -> None:
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("bash", "python3", "mktemp", "dirname", "rm"):
        found = shutil.which(name)
        assert found is not None
        (tools / name).symlink_to(found)
    env = _base_env(tmp_path)
    env["PATH"] = str(tools)
    env["AGENTOS_PROBE_SDK_CONTAINER"] = "1"

    done = _run(env)

    assert done.returncode == 1
    assert "Docker is required" in done.stderr
    assert sorted(path.name for path in tmp_path.iterdir()) == ["bin"]


def test_proxy_port_file_is_readable_by_the_script_under_set_e(tmp_path: Path) -> None:
    port_file = tmp_path / "port"
    env = _base_env(tmp_path)
    env["ANTHROPIC_API_KEY"] = "synthetic-test-key"
    env["AGENTOS_PROBE_PROXY_TOKEN"] = "synthetic-proxy-token"
    proxy = subprocess.Popen(
        ["python3", str(_SCRIPT.parent / "probe_sdk_proxy.py"), "--port-file", str(port_file)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            if port_file.exists() and port_file.stat().st_size > 0:
                break
            assert proxy.poll() is None, "the proxy exited before writing its port"
            time.sleep(0.05)
        read = subprocess.run(
            [
                "bash",
                "-c",
                'set -euo pipefail; IFS= read -r port < "$1"; echo "$port"',
                "_",
                str(port_file),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    finally:
        proxy.terminate()
        proxy.wait(timeout=10)

    assert read.returncode == 0
    assert read.stdout.strip().isdigit()
