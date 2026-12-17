# Local setup

This covers what exists today: the PostgreSQL database with its backup and restore scripts (Phase 1), and the Python backend foundation (M2.1): migrations, the event bus and `agentos serve`. There is no web UI yet. See [IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md).

## Prerequisites

| Tool | Why | Checked with |
|---|---|---|
| Docker Desktop (or Docker Engine + Compose v2) | runs PostgreSQL; from Phase 2 also the agent containers | `docker info`, `docker compose version` |
| git | repository and worktree management | `git --version` |
| `openssl` | generates the database password | `openssl version` |
| Python 3 (any 3.x) | runs `scripts/check_doc_links.py` | `python3 --version` |
| `uv` and Python 3.13 | the backend and its tests (the host's default Python is not used) | `uv --version`, `uv python install 3.13` |

The web UI (Node.js) arrives later in Phase 2. See [NEXT_PHASE_HANDOFF.md](../NEXT_PHASE_HANDOFF.md).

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

## Running the backend

Run these from the **repository root**: the backend reads `.env` from the current directory.

```bash
uv sync                        # install the locked dependencies into .venv
uv run alembic upgrade head    # create the tables (uv run alembic downgrade base removes them)
uv run agentos serve           # API on 127.0.0.1:58780 (AGENTOS_API_PORT or --port)
uv run agentos doctor          # check Docker Desktop readiness
curl -s http://127.0.0.1:58780/api/health    # includes database and Docker readiness
```

`agentos serve` binds to `127.0.0.1` only and has no host option. If the database is down it still starts, and `/api/health` answers 503. Empty `AGENTOS_DATABASE_URL` and `AGENTOS_HOME` values in `.env` mean "not set": the database URL is built from the `POSTGRES_*` values and the home is `~/.agentos`.

`agentos doctor` reports `ready`, `not installed`, `not running`, `starting`, or `Windows-containers mode`, along with the active Docker endpoint and a one-line fix. It allows up to 10 seconds for Docker and exits 0 only when Docker Desktop is ready for Linux containers; unsupported engines and Windows-containers mode exit non-zero. `/api/health` probes PostgreSQL and Docker concurrently, allows up to 2 seconds for Docker, and includes its report under `docker`. Its status and HTTP code depend only on PostgreSQL: Docker readiness does not cause a 503.

## Checks

```bash
scripts/check.sh               # ruff, ruff format, mypy, import-linter, doc links, pytest
scripts/check.sh -k events     # extra arguments go to pytest
```

The integration tests start their own throwaway PostgreSQL (compose project `agentos-test`, port 55440) and remove it afterwards. They never use your database or `.env`. Docker must be running. By default the project is `agentos-test` and the port is 55440; parallel worktrees override them with `AGENTOS_TEST_COMPOSE_PROJECT` (only `agentos-test` or `agentos-test-` plus `[a-z0-9][a-z0-9_-]*` is accepted, so a teardown can never target your `agentos` database) and `AGENTOS_TEST_DB_PORT` (1024 to 65535; 55432 is refused).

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

The backend reads `AGENTOS_DATABASE_URL`. When it is set, the local Docker database is not needed, and the schema and migrations are the same. The URL is checked before any connection is made, and a rejected URL is a configuration error whose message never contains any part of the URL (`agentos serve` exits with code 2 and `alembic` prints `FAILED: ...`, both without a traceback). These are rejected:

- **A character outside printable ASCII.** The URL may contain only printable ASCII characters (U+0020 to U+007E), raw or percent-encoded: a non-ASCII or control character (for example `%C3%A0` or `%00`) in the user name, password, database name or any query value is rejected. A percent-encoded non-ASCII host is accepted: SQLAlchemy does not decode hosts, so libpq receives the literal ASCII text, and the TLS rule still applies to it. libpq splits a value on bytes that psycopg does not quote, so such a character could turn the rest of the value into a new connection keyword (a `hostaddr`, a weaker `sslmode` or a `service`). A space is allowed (`options=-c%20search_path%3Dx`).
- **A malformed URL.** The URL is checked with SQLAlchemy's parser, the one the driver uses. More than one raw `@` after `://`, an `@` in the host, the database name, `host=` or `hostaddr=`, or a bad port is rejected. Percent-encode special characters, especially `@`, in the user name and password. A database name that contains `@` or `:` must be percent-encoded too (`my%40db`, `my%3Adb`); the encoded forms are accepted, a raw `@` or `:` in the database name is not.
- **A non-local host without `sslmode=require` (or `verify-ca` / `verify-full`).** This includes hosts given in a `host=` or `hostaddr=` query parameter, and every `sslmode` given must be strict.
- **A URL that does not name its host.** Give a host after the `@`, or a `host=` query value (a hostname, or a Unix socket directory starting with `/`). Empty entries are rejected too, because libpq would fill them from its own defaults.
- **Query parameter names that are not plain lowercase keywords.** Every name must be letters and underscores only (`sslmode`, `host`, `application_name`). libpq ignores whitespace around a keyword and lets a later duplicate win, so a name such as `+sslmode` would override the checked value.
- **The `service` and `servicefile` query parameters.** They would take the host and TLS settings from a `pg_service.conf` file, outside this check.
- **A libpq environment variable that redirects the connection.** The backend refuses to start while any of `PGHOST`, `PGHOSTADDR`, `PGSERVICE` or `PGSERVICEFILE` is set (even to an empty value), because libpq would use it instead of the checked host. Unset the variable (or variables), and put the host in `AGENTOS_DATABASE_URL`. The backend only reads your environment; it never changes it.

The environment-variable and TLS rules apply equally to the URL assembled from `POSTGRES_*` and `AGENTOS_DB_HOST`. `AGENTOS_DB_HOST` itself may not contain `/`, `?`, `#`, `@`, `,` or whitespace. `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` and `AGENTOS_DB_HOST` may contain only printable ASCII characters (U+0020 to U+007E); anything else is a configuration error that names the variable and never shows its value.

## Verifying the foundation

```bash
bash scripts/verify-foundation.sh
```

This runs every Phase 1 check (and must stay green) against an isolated, throwaway database (project `agentos-verify`, port 55439). Your real database and `.env` are never touched. By default the project is `agentos-verify` and the port is 55439; parallel worktrees override them with `AGENTOS_VERIFY_COMPOSE_PROJECT` (only `agentos-verify` or `agentos-verify-` plus `[a-z0-9][a-z0-9_-]*`) and `AGENTOS_VERIFY_DB_PORT` (1024 to 65535; 55432 is refused); a bad value exits 2 before any Docker command. Expected last line: `ALL CHECKS PASSED`.
