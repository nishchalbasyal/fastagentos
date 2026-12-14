#!/usr/bin/env bash
# Probe the Docker isolation assumptions the AgentOS execution plane relies on
# (docs/ISOLATION_ARCHITECTURE.md §4). This tests the PLATFORM, not AgentOS
# code: run it on any new host OS / Docker version before trusting the design.
#
# Creates a throwaway internal network, a relay container and short-lived probe
# containers, plus a tiny HTTP listener on 127.0.0.1. Removes all of them on exit.
#
# Usage: bash scripts/probe-isolation.sh
# Exit 0 = every expectation held.
set -euo pipefail

NET="agentos-probe-int"
RELAY="agentos-probe-relay"
PORT="${PROBE_PORT:-58799}"
TMP="$(mktemp -d)"
HS_PID=""

cleanup() {
  docker rm -f "$RELAY" >/dev/null 2>&1 || true
  docker network rm "$NET" >/dev/null 2>&1 || true
  [ -n "$HS_PID" ] && kill "$HS_PID" >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT

pass() { printf 'PASS %s\n' "$1"; }
fail() { printf 'FAIL %s: %s\n' "$1" "$2" >&2; exit 1; }

# A probe container with the execution-plane hardening flags.
probe() {
  docker run --rm --network "$NET" --read-only --cap-drop ALL \
    --security-opt no-new-privileges --pids-limit 64 --memory 128m --cpus 0.5 \
    --user 65534:65534 alpine:3 sh -c "$1" 2>&1 | tail -1
}

echo ok > "$TMP/index.html"
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$TMP" >/dev/null 2>&1 &
HS_PID=$!
disown "$HS_PID" 2>/dev/null || true
sleep 1

docker network create --internal "$NET" >/dev/null
docker run -d --name "$RELAY" alpine/socat -d \
  "TCP-LISTEN:8787,fork,reuseaddr" "TCP:host.docker.internal:$PORT" >/dev/null
docker network connect "$NET" "$RELAY"

[ "$(probe 'wget -T 4 -qO- https://example.com >/dev/null 2>&1 && echo REACHABLE || echo BLOCKED')" = BLOCKED ] \
  || fail no_internet "container on the internal network reached the internet"
pass no_internet

[ "$(probe "wget -T 4 -qO- http://host.docker.internal:$PORT >/dev/null 2>&1 && echo REACHABLE || echo BLOCKED")" = BLOCKED ] \
  || fail no_direct_host "container reached a host service without the relay"
pass no_direct_host

[ "$(probe 'wget -T 4 -qO- http://agentos-probe-relay:8787/index.html 2>&1 || echo FAILED')" = ok ] \
  || fail relay_reaches_host "relay path to a 127.0.0.1 host service did not work"
pass relay_reaches_host

[ "$(probe 'touch /probe 2>/dev/null && echo WRITABLE || echo READONLY')" = READONLY ] \
  || fail readonly_rootfs "root filesystem was writable"
pass readonly_rootfs

[ "$(probe 'id -u')" = 65534 ] || fail non_root "container did not run as uid 65534"
pass non_root

[ "$(probe 'ls /var/run/docker.sock >/dev/null 2>&1 && echo PRESENT || echo ABSENT')" = ABSENT ] \
  || fail no_docker_socket "docker socket visible in container"
pass no_docker_socket

echo "ALL ISOLATION PROBES PASSED ($(docker version --format 'Docker {{.Server.Version}}') on $(uname -s) $(uname -m))"
