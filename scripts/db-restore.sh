#!/usr/bin/env bash
# Restore the AgentOS PostgreSQL database from a dump made by db-backup.sh.
#
# Usage: scripts/db-restore.sh --yes <dump_file>
# DESTRUCTIVE: replaces the current contents of every object in the dump.
# Requires --yes. Runs in a single transaction: on error nothing changes.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"

usage() { echo "usage: scripts/db-restore.sh --yes <dump_file>" >&2; exit 2; }

[ "${1:-}" = "--yes" ] || { echo "refusing to restore without --yes (this overwrites the database)" >&2; usage; }
file="${2:-}"
[ -n "$file" ] || usage
[ -f "$file" ] || { echo "no such dump file: $file" >&2; exit 2; }
# A relative dump path is relative to the caller's directory; resolve it before cd.
file="$(cd "$(dirname "$file")" && pwd)/$(basename "$file")"
cd "$root"

docker compose exec -T postgres sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --single-transaction --exit-on-error' < "$file"
echo "restored from $file"
