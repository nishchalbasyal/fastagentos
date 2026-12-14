# Local setup

This covers what exists today (Phase 1): the PostgreSQL database and its backup and restore scripts. The AgentOS application itself does not exist yet. See [IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md).

## Prerequisites

| Tool | Why | Checked with |
|---|---|---|
| Docker Desktop (or Docker Engine + Compose v2) | runs PostgreSQL; from Phase 2 also the agent containers | `docker info`, `docker compose version` |
| git | repository and worktree management | `git --version` |
| `openssl` | generates the database password | `openssl version` |
| Python 3 (any 3.x) | runs `scripts/check_doc_links.py` | `python3 --version` |

Phase 2 adds Python 3.13 (through `uv`) and Node.js for the web UI. See [NEXT_PHASE_HANDOFF.md](../NEXT_PHASE_HANDOFF.md).

## First start

```bash
scripts/init-env.sh            # creates .env (mode 600) with a random POSTGRES_PASSWORD
docker compose up -d --wait    # starts PostgreSQL 18 and waits until it is healthy
docker compose ps              # STATUS should say "healthy"
```

PostgreSQL is published only on `127.0.0.1:55432`. It is not reachable from other machines on your network. Connect from your machine with any PostgreSQL client:

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Data lives in the Docker volume `agentos_pgdata`. It survives `docker compose down` and restarts. **`docker compose down -v` deletes it.**

## Changing the port

If port 55432 is taken, set `AGENTOS_DB_PORT` in `.env` and run `docker compose up -d --wait` again. The database is still bound to `127.0.0.1` only.

## Backup

```bash
scripts/db-backup.sh            # writes backups/agentos-<UTC timestamp>.dump
scripts/db-backup.sh /some/dir  # or another directory
```

Dumps are PostgreSQL custom format, written with mode 600. They contain private project data: keep them out of git (`backups/` and `*.dump` are git-ignored) and out of shared folders.

## Restore

```bash
scripts/db-restore.sh --yes backups/agentos-20261214T120000Z.dump
```

This is destructive. It replaces every object contained in the dump. Without `--yes` the script refuses and changes nothing. The restore runs in a single transaction, so if it fails part-way, the database is left as it was.

## Rotating the password

The PostgreSQL image applies `POSTGRES_PASSWORD` only when it initialises an empty volume. Editing `.env` later does **not** change the password of an existing database. To rotate it:

```bash
openssl rand -hex 24                  # generate a new password
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
# at the psql prompt:  \password agentos      (type the new password twice), then  \q
```

Then put the same value in `.env` as `POSTGRES_PASSWORD`. The `\password` prompt keeps the new password out of your shell history.

## Using a remote PostgreSQL instead

From Phase 2 the backend reads `AGENTOS_DATABASE_URL`. When it is set, the local Docker database is not needed, and the schema and migrations are the same. Use `sslmode=require` (or stricter) for any non-local server.

## Verifying the foundation

```bash
bash scripts/verify-foundation.sh
```

This runs every Phase 1 check against an isolated, throwaway database (project `agentos-verify`, port 55439). Your real database and `.env` are never touched. Expected last line: `ALL CHECKS PASSED`.
