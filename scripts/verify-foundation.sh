#!/usr/bin/env bash
# Phase 1 foundation checks. Exit 0 only if every check passes.
#
# Runs an ISOLATED PostgreSQL stack (project "agentos-verify" and port 55439 by
# default, overridable with AGENTOS_VERIFY_COMPOSE_PROJECT / AGENTOS_VERIFY_DB_PORT;
# its own env file and volume) so it never touches a developer's real AgentOS database.
# Everything it creates is removed on exit.
#
# Usage: bash scripts/verify-foundation.sh
set -euo pipefail

# Validate the overrides first: before any docker command or docker-running trap.
# The project name decides what `down -v` deletes, so it must never be `agentos`.
VERIFY_PROJECT="${AGENTOS_VERIFY_COMPOSE_PROJECT-agentos-verify}"
VERIFY_PORT="${AGENTOS_VERIFY_DB_PORT-55439}"
if ! LC_ALL=C bash -c '[[ "$1" =~ ^agentos-verify(-[a-z0-9][a-z0-9_-]*)?$ ]]' _ "$VERIFY_PROJECT"; then
  echo "AGENTOS_VERIFY_COMPOSE_PROJECT must be 'agentos-verify' or 'agentos-verify-' followed by [a-z0-9][a-z0-9_-]*" >&2
  exit 2
fi
if ! LC_ALL=C bash -c '[[ "$1" =~ ^[0-9]+$ ]]' _ "$VERIFY_PORT" \
  || [ "${#VERIFY_PORT}" -gt 5 ] || [ "$VERIFY_PORT" -lt 1024 ] \
  || [ "$VERIFY_PORT" -gt 65535 ] || [ "$VERIFY_PORT" -eq 55432 ]; then
  echo "AGENTOS_VERIFY_DB_PORT must be a decimal port from 1024 to 65535 and not 55432" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

TMP="$(mktemp -d)"
export COMPOSE_PROJECT_NAME="$VERIFY_PROJECT"
export COMPOSE_ENV_FILES="$TMP/verify.env"
unset POSTGRES_PASSWORD POSTGRES_USER POSTGRES_DB AGENTOS_DB_PORT 2>/dev/null || true

cleanup() {
  docker compose down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT

pass() { printf 'PASS %s\n' "$1"; }
fail() { printf 'FAIL %s: %s\n' "$1" "$2" >&2; exit 1; }

psql_q() {
  docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAq -v ON_ERROR_STOP=1' <<<"$1"
}

write_verify_env() {
  {
    echo "POSTGRES_USER=agentos"
    echo "POSTGRES_DB=agentos"
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)"
    echo "AGENTOS_DB_PORT=$VERIFY_PORT"
  } > "$COMPOSE_ENV_FILES"
}

# --- PostgreSQL runtime (Task 1) --------------------------------------------

check_compose_config_valid() {
  [ -f docker-compose.yml ] || fail compose_config_valid "docker-compose.yml missing"
  docker compose config -q || fail compose_config_valid "docker compose config failed"
  pass compose_config_valid
}

check_password_required() {
  [ -f .env.example ] || fail password_required ".env.example missing"
  if COMPOSE_ENV_FILES="$ROOT/.env.example" docker compose config -q >/dev/null 2>&1; then
    fail password_required "compose rendered with the empty POSTGRES_PASSWORD from .env.example"
  fi
  pass password_required
}

check_loopback_only() {
  docker compose up -d --wait >/dev/null 2>&1 || fail loopback_only "postgres did not become healthy"
  local published
  published="$(docker compose port postgres 5432)"
  [ "$published" = "127.0.0.1:$VERIFY_PORT" ] || fail loopback_only "published as '$published'"
  pass loopback_only
}

check_persists_across_restart() {
  psql_q "CREATE TABLE verify_probe(v text); INSERT INTO verify_probe VALUES ('alpha');"
  docker compose down >/dev/null 2>&1
  docker compose up -d --wait >/dev/null 2>&1 || fail persists_across_restart "restart failed"
  [ "$(rows)" = "alpha" ] || fail persists_across_restart "row lost after down/up"
  pass persists_across_restart
}

rows() { psql_q "SELECT string_agg(v, ',' ORDER BY v) FROM verify_probe;"; }

check_backup_restore_roundtrip() {
  [ -x scripts/db-backup.sh ] && [ -x scripts/db-restore.sh ] || fail backup_restore_roundtrip "scripts missing or not executable"
  local dump
  dump="$(scripts/db-backup.sh "$TMP/backups")"
  [ -s "$dump" ] || fail backup_restore_roundtrip "backup file '$dump' missing or empty"
  psql_q "INSERT INTO verify_probe VALUES ('beta');"
  [ "$(rows)" = "alpha,beta" ] || fail backup_restore_roundtrip "setup insert failed"
  scripts/db-restore.sh --yes "$dump" >/dev/null
  [ "$(rows)" = "alpha" ] || fail backup_restore_roundtrip "after restore rows are '$(rows)'"
  BACKUP_FILE="$dump"
  pass backup_restore_roundtrip
}

check_restore_requires_yes() {
  psql_q "INSERT INTO verify_probe VALUES ('gamma');"
  if scripts/db-restore.sh "$BACKUP_FILE" >/dev/null 2>&1; then
    fail restore_requires_yes "restore ran without --yes"
  fi
  [ "$(rows)" = "alpha,gamma" ] || fail restore_requires_yes "data changed without --yes: '$(rows)'"
  pass restore_requires_yes
}

check_paths_relative_to_caller() {
  # Relative path arguments resolve against the caller's directory (which may
  # contain spaces), not against the repository root the scripts cd into.
  local here="$TMP/caller dir" dump expected
  mkdir -p "$here"
  dump="$(cd "$here" && "$ROOT/scripts/db-backup.sh" "rel backups")" || fail paths_relative_to_caller "backup failed"
  if [ -e "$ROOT/rel backups" ]; then
    rm -rf "$ROOT/rel backups"
    fail paths_relative_to_caller "backup went under the repository root (printed '$dump'), not the caller's directory"
  fi
  expected="$here/rel backups/$(basename "$dump")"
  [ -s "$expected" ] && [ "$dump" -ef "$expected" ] || fail paths_relative_to_caller "printed '$dump', expected '$expected'"
  psql_q "INSERT INTO verify_probe VALUES ('delta');"
  (cd "$here" && "$ROOT/scripts/db-restore.sh" --yes "rel backups/$(basename "$dump")" >/dev/null) \
    || fail paths_relative_to_caller "restore of a path relative to the caller failed"
  [ "$(rows)" = "alpha,gamma" ] || fail paths_relative_to_caller "after restore rows are '$(rows)'"
  pass paths_relative_to_caller
}

check_secrets_ignored() {
  local p
  for p in .env .env.local backups/x.dump foo.dump; do
    git check-ignore -q "$p" || fail secrets_ignored "'$p' is not git-ignored"
  done
  if git check-ignore -q .env.example; then fail secrets_ignored ".env.example must stay tracked"; fi
  pass secrets_ignored
}

check_init_env() {
  # Run against a throwaway copy so the developer's real .env is never touched.
  local r="$TMP/init-env-root" out pw
  mkdir -p "$r/scripts"
  cp .env.example "$r/.env.example"
  [ -f scripts/init-env.sh ] || fail init_env "scripts/init-env.sh missing"
  cp scripts/init-env.sh "$r/scripts/init-env.sh"
  out="$(bash "$r/scripts/init-env.sh")"
  [ -f "$r/.env" ] || fail init_env ".env not created"
  [ "$(stat -f %Lp "$r/.env" 2>/dev/null || stat -c %a "$r/.env")" = "600" ] || fail init_env ".env is not mode 600"
  pw="$(sed -n 's/^POSTGRES_PASSWORD=//p' "$r/.env")"
  [ "${#pw}" -eq 48 ] || fail init_env "generated password has length ${#pw}, expected 48"
  case "$out" in *"$pw"*) fail init_env "password was printed";; esac
  bash "$r/scripts/init-env.sh" >/dev/null 2>&1
  [ "$(sed -n 's/^POSTGRES_PASSWORD=//p' "$r/.env")" = "$pw" ] || fail init_env "second run overwrote .env"
  pass init_env
}

# --- Repository skeleton and documentation (Task 2+) -------------------------

SKELETON_FILES=(
  LICENSE README.md .gitignore .env.example docker-compose.yml
  apps/web/README.md backend/README.md database/migrations/README.md
  agent_templates/README.md tests/README.md
  docs/README.md docs/development/LOCAL_SETUP.md
  scripts/check_doc_links.py
)

check_link_checker_detects_broken() {
  [ -f scripts/check_doc_links.py ] || fail link_checker_detects_broken "scripts/check_doc_links.py missing"
  local d="$TMP/links" out rc=0
  mkdir -p "$d/sub"
  printf '# Frag\n[ok](sub/b.md) [web](https://example.com) [anchor](#x) [bad](missing.md)\n' > "$d/a.md"
  printf '[up](../a.md#frag) [bad2](nope/c.md) [badanchor](../a.md#no-such-heading)\n```\n[fenced](inside-fence.md)\n```\nsee `[x](inline-code.md)` here\n' > "$d/sub/b.md"
  out="$(python3 scripts/check_doc_links.py "$d" 2>&1)" || rc=$?
  [ "$rc" -eq 1 ] || fail link_checker_detects_broken "exit $rc, expected 1"
  case "$out" in *missing.md*) ;; *) fail link_checker_detects_broken "did not report missing.md";; esac
  case "$out" in *nope/c.md*) ;; *) fail link_checker_detects_broken "did not report nope/c.md";; esac
  case "$out" in *"../a.md#no-such-heading"*) ;; *) fail link_checker_detects_broken "did not report a missing anchor";; esac
  local valid
  for valid in "-> sub/b.md" "-> ../a.md#frag" "-> https://example.com" "-> #x" "-> inside-fence.md" "-> inline-code.md"; do
    case "$out" in *"$valid"*) fail link_checker_detects_broken "reported a valid or fenced link '$valid'";; esac
  done
  pass link_checker_detects_broken
}

check_doc_links_resolve() {
  python3 scripts/check_doc_links.py . || fail doc_links_resolve "broken relative links (listed above)"
  pass doc_links_resolve
}

check_skeleton_present() {
  local f
  for f in "${SKELETON_FILES[@]}"; do
    [ -e "$f" ] || fail skeleton_present "missing $f"
  done
  pass skeleton_present
}

# --- Example agent package (Task 8) -------------------------------------------

PKG_DIR="agent_templates/frontend-developer"

check_example_package_checksums() {
  [ -f "$PKG_DIR/CHECKSUMS" ] || fail example_package_checksums "$PKG_DIR/CHECKSUMS missing"
  (cd "$PKG_DIR" && shasum -a 256 -c --quiet CHECKSUMS) || fail example_package_checksums "checksum mismatch"
  # every file except CHECKSUMS itself must be listed
  local listed actual
  listed="$(cd "$PKG_DIR" && awk '{print $2}' CHECKSUMS | sed 's|^\./||' | sort)"
  actual="$(cd "$PKG_DIR" && find . -type f ! -name CHECKSUMS | sed 's|^\./||' | sort)"
  [ "$listed" = "$actual" ] || fail example_package_checksums "CHECKSUMS does not list exactly the package files"
  pass example_package_checksums
}

check_example_package_yaml_parses() {
  [ -d "$PKG_DIR" ] || fail example_package_yaml_parses "$PKG_DIR missing"
  docker run --rm -v "$ROOT/$PKG_DIR":/p:ro python:3.13-alpine sh -c '
    pip install -q --disable-pip-version-check --root-user-action=ignore pyyaml==6.0.4 >/dev/null 2>&1 || exit 3
    python - <<PY
import pathlib, sys, yaml
files = sorted(pathlib.Path("/p").rglob("*.yaml"))
assert files, "no yaml files"
for f in files:
    yaml.safe_load(f.read_text())
m = yaml.safe_load(pathlib.Path("/p/manifest.yaml").read_text())
assert m["apiVersion"] == "agentos/package/v1alpha1", m.get("apiVersion")
assert m["kind"] == "AgentPackage"
for key in ("id", "name", "version", "role", "description", "license", "contributors", "compatibility"):
    assert key in m, "manifest missing " + key
print(len(files), "yaml files ok")
PY' || fail example_package_yaml_parses "YAML invalid or manifest incomplete"
  pass example_package_yaml_parses
}

# Usage: verify-foundation.sh [check_name ...]   (no args = all checks)
main() {
  write_verify_env
  if [ $# -gt 0 ]; then
    local c
    for c in "$@"; do "check_$c"; done
    echo "SELECTED CHECKS PASSED"
    return
  fi
  check_link_checker_detects_broken
  check_doc_links_resolve
  check_skeleton_present
  check_init_env
  check_compose_config_valid
  check_password_required
  check_loopback_only
  check_persists_across_restart
  check_backup_restore_roundtrip
  check_restore_requires_yes
  check_paths_relative_to_caller
  check_secrets_ignored
  check_example_package_checksums
  check_example_package_yaml_parses
  echo "ALL CHECKS PASSED"
}

main "$@"
