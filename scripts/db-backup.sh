#!/usr/bin/env bash
# Back up the AgentOS PostgreSQL database to a custom-format dump.
#
# Usage: scripts/db-backup.sh [output_dir]     (default: ./backups)
# Prints the path of the dump it wrote. Dumps contain private project data:
# they are written with mode 600 and backups/ is git-ignored.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"

# A relative output_dir is relative to the caller's directory; resolve it before cd.
out_dir="${1:-$root/backups}"
mkdir -p "$out_dir"
out_dir="$(cd "$out_dir" && pwd)"
cd "$root"
file="$out_dir/agentos-$(date -u +%Y%m%dT%H%M%SZ).dump"

umask 077
tmp="$file.partial"
# Credentials come from the container's own environment, not the host shell.
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$tmp"
[ -s "$tmp" ] || { rm -f "$tmp"; echo "backup failed: empty dump" >&2; exit 1; }
mv "$tmp" "$file"
chmod 600 "$file"
echo "$file"
