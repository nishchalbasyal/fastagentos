#!/usr/bin/env bash
set -euo pipefail

if [[ "${AGENTOS_PROBE_SDK_CONTAINER:-}" != "1" ]]; then
  echo "SKIP: set AGENTOS_PROBE_SDK_CONTAINER=1 to run the SDK container probe"
  exit 0
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
IMAGE="python:3.13-slim"
SDK_VERSION="0.2.195"
CONTAINER_NAME="agentos-sdk-probe-$$-$RANDOM"
PROXY_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
PORT_FILE="$(mktemp "${TMPDIR:-/tmp}/agentos-sdk-probe-port.XXXXXX")"
OUTPUT_FILE="$(mktemp "${TMPDIR:-/tmp}/agentos-sdk-probe-output.XXXXXX")"
PROXY_PID=""
CONTAINER_CREATED=0

cleanup() {
  local exit_status=$?
  trap - EXIT

  if [[ "$CONTAINER_CREATED" == "1" ]]; then
    if ! docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1; then
      echo "Failed to remove probe container $CONTAINER_NAME" >&2
      exit_status=1
    fi
  fi
  if [[ -n "$PROXY_PID" ]]; then
    if kill -0 "$PROXY_PID" >/dev/null 2>&1 && ! kill "$PROXY_PID" >/dev/null 2>&1; then
      echo "Failed to stop the local credential proxy" >&2
      exit_status=1
    fi
    wait "$PROXY_PID" >/dev/null 2>&1 || true
  fi
  if ! rm -f "$PORT_FILE" "$OUTPUT_FILE"; then
    echo "Failed to remove the probe's temporary files" >&2
    exit_status=1
  fi
  exit "$exit_status"
}
trap cleanup EXIT

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is required to run the SDK container probe" >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Docker is installed but its daemon is unavailable" >&2
  exit 1
fi
if ! docker pull --platform linux/arm64 "$IMAGE" >/dev/null 2>&1; then
  echo "Unable to pull $IMAGE for linux/arm64; verify Docker platform support and network access" >&2
  exit 1
fi

AGENTOS_PROBE_PROXY_TOKEN="$PROXY_TOKEN" \
  python3 "$SCRIPT_DIR/probe_sdk_proxy.py" --port-file "$PORT_FILE" &
PROXY_PID=$!

for ((attempt = 0; attempt < 50; attempt++)); do
  if [[ -s "$PORT_FILE" ]]; then
    break
  fi
  if ! kill -0 "$PROXY_PID" >/dev/null 2>&1; then
    echo "The local credential proxy failed to start" >&2
    exit 1
  fi
  sleep 0.1
done
if [[ ! -s "$PORT_FILE" ]]; then
  echo "Timed out waiting for the local credential proxy" >&2
  exit 1
fi
# `read` returns 1 at a final line without a newline; under `set -e` that would end the probe silently.
IFS= read -r PROXY_PORT < "$PORT_FILE" || [[ -n "$PROXY_PORT" ]]
if [[ ! "$PROXY_PORT" =~ ^[0-9]+$ ]] || [[ "$PROXY_PORT" == "0" ]]; then
  echo "The local credential proxy returned an invalid port" >&2
  exit 1
fi

CONTAINER_PROGRAM="python -m pip install --no-cache-dir claude-agent-sdk==$SDK_VERSION && python -"
# --interactive keeps the container's stdin open; without it `python -` reads an empty program.
if ! docker create \
  --interactive \
  --platform linux/arm64 \
  --name "$CONTAINER_NAME" \
  --add-host host.docker.internal:host-gateway \
  --env "ANTHROPIC_BASE_URL=http://host.docker.internal:$PROXY_PORT" \
  --env "ANTHROPIC_AUTH_TOKEN=$PROXY_TOKEN" \
  "$IMAGE" sh -ec "$CONTAINER_PROGRAM" >/dev/null; then
  echo "Unable to create the linux/arm64 SDK probe container" >&2
  exit 1
fi
CONTAINER_CREATED=1

python3 "$SCRIPT_DIR/probe_sdk_proxy.py" --check-container "$CONTAINER_NAME"

docker start --attach --interactive "$CONTAINER_NAME" <<'PY' | tee "$OUTPUT_FILE"
import asyncio
import sys
import time
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKError, query


async def probe() -> None:
    config_dir = Path("/tmp/agentos-sdk-probe/claude")
    cwd = config_dir.parent
    config_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    cwd.mkdir(mode=0o700, exist_ok=True)
    options = ClaudeAgentOptions(
        tools=[],
        setting_sources=[],
        mcp_servers={},
        env={
            "CLAUDE_CONFIG_DIR": str(config_dir),
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        },
        cwd=cwd,
        max_turns=1,
        include_partial_messages=True,
    )
    started = time.perf_counter()
    chunks = 0
    first_delta_at = None
    result_at = None
    result_seen = False
    async for message in query(
        prompt="Write a friendly greeting of at least forty words.",
        options=options,
    ):
        event = getattr(message, "event", None)
        if isinstance(event, dict) and event.get("type") == "content_block_delta":
            delta = event.get("delta")
            if (
                isinstance(delta, dict)
                and delta.get("type") == "text_delta"
                and isinstance(delta.get("text"), str)
                and delta["text"]
            ):
                chunks += 1
                if first_delta_at is None:
                    first_delta_at = time.monotonic()
        if hasattr(message, "subtype") and hasattr(message, "is_error"):
            result_seen = True
            result_at = time.monotonic()
            if message.is_error:
                raise RuntimeError("The SDK returned an error result")
            break
    latency_ms = (time.perf_counter() - started) * 1000
    if not result_seen:
        raise RuntimeError("The SDK returned no result")
    if chunks < 2:
        raise RuntimeError("The SDK returned fewer than two streaming text chunks")
    if first_delta_at is None or result_at is None or result_at <= first_delta_at:
        raise RuntimeError("Text deltas did not arrive before the result")
    stream_gap_ms = (result_at - first_delta_at) * 1000
    print(
        f"stream_chunks={chunks} latency_ms={latency_ms:.0f} "
        f"first_text_delta_monotonic={first_delta_at:.6f} "
        f"result_monotonic={result_at:.6f} stream_gap_ms={stream_gap_ms:.3f}"
    )


try:
    asyncio.run(probe())
except (ClaudeSDKError, RuntimeError) as error:
    print(f"SDK probe failed: {type(error).__name__}", file=sys.stderr)
    raise SystemExit(1) from None
PY

if ! grep -q '^stream_chunks=' "$OUTPUT_FILE"; then
  echo "The probe container printed no measurement: the SDK did not run" >&2
  exit 1
fi
echo "SDK container probe passed"
