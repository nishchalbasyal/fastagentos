# AgentOS — Implementation Status

This document is the **source of truth** for what exists. Every claim below is backed by a file in the repository or by a command whose output is recorded in §10. Anything not listed as implemented is **planned only**.

- **Last updated:** 2026-12-17
- **Phase:** 1 (architecture and foundation): **complete**
- **Phase 2:** in progress. **M2.1 Foundation: complete** (2026-12-15), merged to `main` (b27590c)
- **Desktop Beta:** Docker endpoint discovery and readiness are implemented in `agentos.infrastructure.isolation`; Windows acceptance checks remain owner-run.
- **Next milestones:** M2.2 Session Manager, M2.3 MultiAgent Manager and M2.4 Repo Manager, built in parallel on separate branches. Their plans are drafted and reviewed, not yet committed ([NEXT_PHASE_HANDOFF.md](NEXT_PHASE_HANDOFF.md))

## 1. Current state in one paragraph

The repository holds:
- the complete Phase 1 architecture: 15 documents in `docs/` and 11 ADRs;
- a local PostgreSQL 18 runtime in Docker Compose, loopback-only, with a required password, backup and restore scripts, and verified persistence;
- a platform probe that confirmed the Docker isolation assumptions on this machine;
- one reference agent package with integrity checksums;
- a verification script that tests all of the above.

Since M2.1 it also holds the Python backend foundation:
- the `agentos` package (`backend/agentos/`): settings, UUIDv7 ids, errors and a clock (`core`); an async PostgreSQL engine; the `EventBus` with transactional persistence; and `agentos serve` with `GET /api/health`;
- the first Alembic migration (`projects`, `events`, `user_settings`), with an append-only `events` table;
- 335 tests (unit and integration) and `scripts/check.sh` (ruff, mypy, import-linter, doc links, pytest);
- import-linter rules for the module layers, the SDK boundary and the Docker boundary ([ADR 0012](decisions/0012-python-tooling-and-ids.md)).

There is **still no web app, no pillar and no agent running**. Phase 1 and M2.1 are both on `main`.

## 2. Completed in Phase 1

| Area | What exists | Evidence |
|---|---|---|
| Product requirements | 45 functional requirements in 12 areas, NFR-1 to NFR-10, UI sections, Phase 2 success criteria | [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md) |
| Architecture | Modular monolith; control plane (5 pillars + shared services) and execution plane (containers); module layout and dependency rules; process model; stack | [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) |
| Five core pillars | Master Agent, Session Manager, Feedback Agent, MultiAgent Manager, Repo Manager: responsibilities, Protocol interfaces, events, owned tables, failure handling, test fakes | [CORE_PILLARS.md](CORE_PILLARS.md) |
| Isolated execution | Container template, mounts, internal network + relay, Agent Gateway, execution grants, repository workflow, lifecycle, failure handling, limitations | [ISOLATION_ARCHITECTURE.md](ISOLATION_ARCHITECTURE.md) |
| Resource & Device Manager | Deny-by-default device permissions, inventory, capacity model with measured numbers, admission, adaptive management, dashboard, platform limits | [RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md) |
| Database design | 33 tables, each with one owner and a privacy class; conventions, transactions, pooling, migrations, backup | [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) |
| Lifecycle | 5 state machines (project, task, agent instance, session, approval), checkpoints and recovery, the 17-step flow | [AGENT_LIFECYCLE.md](AGENT_LIFECYCLE.md) |
| Experience | Private vs community separation, improvement pipeline, export allowlist and blocklist | [AGENT_EXPERIENCE.md](AGENT_EXPERIENCE.md) |
| Package format | `agentos/package/v1alpha1`, `CHECKSUMS` integrity, forbidden content, install validation, rollback | [AGENT_PACKAGE_SPEC.md](AGENT_PACKAGE_SPEC.md) |
| Hub design | Separate service, API contract, static-only verification, publish flow | [COMMUNITY_HUB_ARCHITECTURE.md](COMMUNITY_HUB_ARCHITECTURE.md) |
| Security | 18-row threat model, credentials, approvals, controlled git, local API, terms and branding, limitations | [SECURITY.md](SECURITY.md) |
| Decisions | ADRs 0001–0011 | [decisions/README.md](decisions/README.md) |
| UI design direction | The owner's designs (project workspace, Workforce, Agent library + import dialog, Run activity, Resources & devices + limits dialog), each mapped element by element to tables and pillars, with the differences to resolve | [design/README.md](design/README.md) |
| Roadmap and handoff | Phases 2–4, milestones M2.1–M2.12 with acceptance criteria; the five pillars first (owner priority) | [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md), [NEXT_PHASE_HANDOFF.md](NEXT_PHASE_HANDOFF.md) |
| Database runtime | `docker-compose.yml` (postgres:18-alpine, `127.0.0.1` only, required password, healthcheck, named volume) | §10 checks `compose_config_valid`, `password_required`, `loopback_only`, `persists_across_restart` |
| Environment setup | `scripts/init-env.sh` creates `.env` with a random 48-hex password, mode 600, never printed | §10 check `init_env` |
| Backup and restore | `scripts/db-backup.sh`, `scripts/db-restore.sh --yes` | §10 checks `backup_restore_roundtrip`, `restore_requires_yes`, `paths_relative_to_caller` |
| Secret hygiene | `.gitignore` excludes `.env*` (except the example) and dumps | §10 check `secrets_ignored` |
| Doc link checker | `scripts/check_doc_links.py`: relative links and cross-file heading anchors | §10 checks `link_checker_detects_broken`, `doc_links_resolve` |
| Isolation platform probe | `scripts/probe-isolation.sh`: 6 Docker isolation properties | §10.2 |
| Reference agent package | `agent_templates/frontend-developer/` with `CHECKSUMS` | §10 checks `example_package_checksums`, `example_package_yaml_parses` |
| Licence | Apache-2.0 `LICENSE` (official text, sha256 `cfc7749b…d30`) | `shasum -a 256 LICENSE` |

## 3. Not implemented (planned)

These are **designed, not built**. Each one maps to a roadmap milestone:

| Component | Milestone |
|---|---|
| Session Manager pillar, `AgentRuntime` adapter (Claude Agent SDK), SDK-in-container probe | M2.2 |
| MultiAgent Manager pillar, local package installer and registry (reference package only) | M2.3 |
| Repo Manager pillar | M2.4 |
| Feedback Agent pillar | M2.5 |
| Master Agent pillar, all five pillars end to end on a fake runtime | M2.6 |
| Isolation Manager, Agent Gateway, runner image, relay, execution grants; first real specialist | M2.7 |
| Resource & Device Manager (full; a fixed-concurrency policy stands in from M2.3) | M2.8 |
| REST/WebSocket API, React web UI | M2.9 |
| Recovery hardening | M2.10 |
| Private experience and memory | M2.11 |
| More specialist roles (backend, QA, DevOps, AI Engineer, …) | M2.12 |
| AgentOS Hub | Phase 3 |
| Hub integration (pull, publish, update) | Phase 4 |

Done in M2.1 and therefore no longer planned: the Python project, settings, storage, the first migration (3 of the 33 tables), the EventBus and `/api/health`. The other 30 tables arrive with the milestone that owns them. `apps/web/` and `agent_templates/` still hold only a README.

## 4. Files

| Path | Purpose |
|---|---|
| `README.md`, `LICENSE` | Project overview; Apache-2.0 |
| `.env.example`, `.gitignore` | Configuration template (no secrets); ignore rules |
| `docker-compose.yml` | PostgreSQL service |
| `scripts/init-env.sh` | Create `.env` with a generated password |
| `scripts/db-backup.sh`, `scripts/db-restore.sh` | Backup and restore |
| `scripts/verify-foundation.sh` | Phase 1 test harness (14 checks, selective mode); still green after M2.1 |
| `scripts/check.sh` | M2.1: ruff, ruff format, mypy, import-linter, doc links, pytest (extra arguments go to pytest) |
| `scripts/check_doc_links.py` | Markdown link and anchor checker (standard library only) |
| `scripts/probe-isolation.sh` | Docker isolation platform probe |
| `docs/*.md` (15) | Architecture documents: the 11 required + `README.md`, `CORE_PILLARS.md`, `ISOLATION_ARCHITECTURE.md`, `RESOURCE_AND_DEVICE_MANAGEMENT.md` |
| `docs/decisions/` | ADRs 0001–0012 + index |
| `docs/development/LOCAL_SETUP.md` | Local setup guide |
| `docs/design/` | Owner's screen designs: 7 notes, 3 images saved (project workspace, import dialog, run activity). The Workforce, Agent library, Resources, limits-dialog, New project and Agent details images were shared in chat only and are described in text. |
| `docs/superpowers/specs/`, `docs/superpowers/plans/` | Phase 1 design and plan; the M2.1 plan |
| `agent_templates/frontend-developer/` | Reference package (13 files incl. `CHECKSUMS`) |
| `pyproject.toml`, `uv.lock`, `.python-version` | M2.1: package `agentos` 0.1.0, Python `>=3.13,<3.14` (pinned `3.13`), hatchling build, pinned dependencies, tool configuration |
| `backend/agentos/core/` | `settings.py`, `ids.py` (UUIDv7), `errors.py`, `clock.py` |
| `backend/agentos/infrastructure/storage/postgres/` | `engine.py` (async engine), `models.py` (`projects`, `events`, `user_settings`) |
| `backend/agentos/infrastructure/events/` | `bus.py` (EventBus), `model.py` (event envelope), `redaction.py` |
| `backend/agentos/api/`, `backend/agentos/cli.py` | FastAPI app with `/api/health` and the trusted-host guard; the `agentos serve` command |
| `alembic.ini`, `database/migrations/` | Alembic setup and revision `0001` |
| `tests/unit/`, `tests/integration/` | 335 tests; integration tests use an isolated compose project (`agentos-test`, port 55440; both overridable, see [LOCAL_SETUP](development/LOCAL_SETUP.md)) |
| `apps/web/`, `agent_templates/` | README placeholders describing planned contents |

## 5. Environment and dependencies

**Measured on the development machine (2026-12-14):**

| Item | Value |
|---|---|
| Host | Apple M5, 10 cores (4 performance + 6 efficiency), 24 GiB RAM, 308 GiB free disk; macOS (Darwin 25.6.0, arm64) |
| GPU | Apple M5 (Metal 4); **not available to Docker containers** |
| Docker Desktop | 29.9.3, Compose v5.7.0; VM: 10 CPUs, 7.7 GiB (8,319,438,848 bytes) |
| Python | 3.15.2 on the host. **3.13.18** installed with `uv python install 3.13` (2026-12-14) for Phase 2. |
| uv | **0.13.15** (Homebrew), installed 2026-12-14 |
| Node | 26.13.1 |
| git | 2.50.1 |
| Not installed | `pnpm`, `psql` (the database scripts run `psql`, `pg_dump` and `pg_restore` inside the container, so no host client is needed) |

**Runtime dependencies used today:** Docker and Docker Compose, bash, Python 3 (standard library only, for the link checker), `openssl`, `shasum`, and, since M2.1, `uv` with Python 3.13. Images: `postgres:18-alpine`, `alpine/socat` and `python:3.13-alpine` (the last two only for the probe and the YAML check).

**Python dependencies installed in M2.1** (pinned in `pyproject.toml`, locked in `uv.lock`; checked on PyPI 2026-12-14):
- runtime: `fastapi` 0.168.1, `uvicorn` 0.57.0, `sqlalchemy` 2.1.10, `alembic` 1.20.1, `psycopg[binary]` 3.3.10, `pydantic` 2.14.4, `pydantic-settings` 2.16.4, `pyyaml` 6.0.4;
- dev: `pytest` 9.2.0, `pytest-asyncio` 1.5.0, `httpx` 0.29.0, `ruff` 0.17.7, `mypy` 2.4.1, `import-linter` 2.17;
- build: `hatchling` 1.33.0.

**Still not installed:** `claude-agent-sdk` (added in M2.2), a Docker client library, `psutil`, and all frontend dependencies. Pins for them are in [SYSTEM_ARCHITECTURE.md §12](SYSTEM_ARCHITECTURE.md#12-technology-stack).

## 6. Commands

```bash
scripts/init-env.sh                          # create .env (once)
docker compose up -d --wait                  # start PostgreSQL on 127.0.0.1:${AGENTOS_DB_PORT:-55432}
docker compose down                          # stop (data kept in the named volume)
scripts/db-backup.sh [dir]                   # → backups/agentos-<UTC>.dump
scripts/db-restore.sh --yes <file.dump>      # replace the database contents
bash scripts/verify-foundation.sh            # all Phase 1 checks (uses an isolated stack on port 55439 by default)
bash scripts/verify-foundation.sh <check>…   # selected checks only
bash scripts/probe-isolation.sh              # Docker isolation platform probe
python3 scripts/check_doc_links.py [root]    # Markdown link + anchor check
```

M2.1 commands (run from the repository root, with the developer database up):

```bash
uv sync                                      # install the locked dependencies into .venv
uv run alembic upgrade head                  # create or update the schema (alembic downgrade base removes it)
uv run agentos serve                         # API on 127.0.0.1:${AGENTOS_API_PORT:-58780}; GET /api/health
scripts/check.sh [pytest args]               # ruff, mypy, import-linter, doc links, pytest (335 tests)
```

`scripts/check.sh` starts its own database (compose project `agentos-test`, port 55440) and removes it afterwards. The test and verify project names and ports are defaults that can be overridden with four variables, for parallel worktrees; see [LOCAL_SETUP](development/LOCAL_SETUP.md).

`verify-foundation.sh` never touches the developer's own database or `.env`. It uses Compose project `agentos-verify` with a temporary env file, and removes its containers and volumes on exit.

## 7. Open decisions (owner)

| # | Decision | Blocks | Notes |
|---|---|---|---|
| 1 | ~~Approve installing `uv`~~ | done | **Approved and done 2026-12-14:** uv 0.13.15, Python 3.13.18 |
| 2 | ~~Commit the Phase 1 work~~ | done | **Approved 2026-12-14:** one commit on `main`, not pushed. No remote was configured then. |
| 3 | Final product name | Phase 3 (public Hub) | "AgentOS" is used by several unrelated projects and a PyPI package. The owner's design uses **"Conduit"**, which has not been checked for existing uses. |
| 4 | Legal review: SDK Commercial Terms vs the SDK's MIT licence vs AgentOS Apache-2.0 | Any distribution | AgentOS depends on `claude-agent-sdk` as a normal dependency and does not vendor it |
| 5 | Should the Hub ever run a verification service? | Phase 3 | Today the Hub does static checks only ([COMMUNITY_HUB_ARCHITECTURE.md §9](COMMUNITY_HUB_ARCHITECTURE.md#9-open-decisions)) |
| 6 | Docker Desktop memory size | none (tuning) | The 7.7 GiB VM leaves about 5.9 GiB for agents: two default 2 GiB developer workers at once, not three ([RESOURCE_AND_DEVICE_MANAGEMENT.md §4](RESOURCE_AND_DEVICE_MANAGEMENT.md#4-capacity-model)). Raising Docker Desktop's memory raises capacity. |
| 7 | Default model per role, host mode | M2.2 / M2.3 | [PRODUCT_REQUIREMENTS.md §11](PRODUCT_REQUIREMENTS.md#11-open-product-questions) |
| 8 | Package signing | Phase 3 | Not in `v1alpha1` |
| 9 | Free-text project chat with the Master Agent (the design's "Message Master Agent…" and "New chat") | M2.6 / M2.9 | Not in the current interfaces or schema. Proposed handling: [design/PROJECT_WORKSPACE_SCREEN.md §3](design/PROJECT_WORKSPACE_SCREEN.md#3-differences-from-the-current-documents-to-resolve-before-m29) D1 |
| 10 | "Runs" within a project (the design's "Run #014" on its own branch) | M2.6 / M2.9 | Today: one plan at a time, one integration branch. Proposed handling: same section, D2 |
| 11 | Container access to a port on the host (the design's QA request for `127.0.0.1:4173`) | M2.7 | Forbidden by the isolation design today. Recommendation: not in v1; run the app under test in the same container ([design/RESOURCES_SCREEN.md](design/RESOURCES_SCREEN.md#3-differences-from-the-current-documents) R3) |
| 12 | Further design questions: navigation, DevOps and Docker, reviewer packages, package inbox, archive name | M2.9 | Listed in [design/README.md](design/README.md#decisions-these-designs-raise) |

## 8. Decisions made

Architecture decisions: ADRs [0001](decisions/0001-modular-monolith.md) to [0011](decisions/0011-resource-and-device-manager.md). A summary is in [NEXT_PHASE_HANDOFF.md §2](NEXT_PHASE_HANDOFF.md#2-decisions-not-to-reopen-without-a-new-adr).

Implementation decisions made during Phase 1:
- **Owner priority (2026-12-14): build the five core pillars first** (Master Agent, Session Manager, Feedback Agent, MultiAgent Manager, Repo Manager). Specialist roles come later (M2.12). Until then the only specialist is the reference `frontend-developer` package, and until M2.7 specialists run only against a fake runtime ([DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md#phase-2-local-agentos-core)).
- PostgreSQL **18** (not 19.0, which is newer and less proven). Host port **55432** to avoid clashing with a local 5432. API port 58780, gateway port 58787.
- The Python driver is **psycopg 3**, not asyncpg, so sync and async share one driver (Alembic and the app).
- `SessionStatus` = `starting, active, interrupted, completed, failed, timed_out, budget_exhausted, abandoned`. "Recovered" is an event, not a state.
- Hub verification is **static only**. Benchmarks run on users' machines and are reported with their provenance.
- The link checker validates cross-file heading anchors (added at the end of Phase 1, test-first).

Implementation decisions made in M2.1 (details in [ADR 0012](decisions/0012-python-tooling-and-ids.md)):
- **hatchling 1.33.0** builds the package from `backend/`; **import-linter 2.17** enforces the module rules; both are now chosen (SYSTEM_ARCHITECTURE §12).
- **UUIDv7 is generated in-house** (Python 3.13 has no `uuid.uuid7`), and replaced by the standard library on Python 3.14.
- **`events` is append-only by trigger**: UPDATE and TRUNCATE are rejected, DELETE only as a cascade from `projects` or inside a retention transaction that sets `agentos.events_retention`.
- **Event ids are assigned in commit order** by a transaction-scoped advisory lock taken by `record` (idempotent within a transaction), so `replay(after_id=n)` never skips an event. Event-writing transactions are serialised.
- **An empty `AGENTOS_DATABASE_URL` or `AGENTOS_HOME` in `.env` means unset.** The URL is then assembled from `POSTGRES_*` with the password percent-encoded. A non-loopback host needs `sslmode=require` or stricter, and the URL must name its host; `service`/`servicefile` parameters and the `PGHOST`, `PGHOSTADDR`, `PGSERVICE` and `PGSERVICEFILE` environment variables are refused ([LOCAL_SETUP.md](development/LOCAL_SETUP.md#using-a-remote-postgresql-instead)).
- **`agentos serve` binds `127.0.0.1` only** (no host option) and rejects a foreign `Host` header with 400. The server starts even when the database is down, and `/api/health` then answers 503 without exception text.
- **`.env` is read from the current directory**, so run the commands from the repository root.

## 9. Known issues and risks

- **Python version.** The host default is 3.15.2, and the SDK declares support up to 3.13. Phase 2 runs under the uv-managed 3.13.18 (`requires-python = ">=3.13,<3.14"`, `.python-version` = `3.13`), never the host default.
- **Three import rules are not yet enforced** (listed in [ADR 0012](decisions/0012-python-tooling-and-ids.md), from SYSTEM_ARCHITECTURE §4). They need modules that do not exist yet:
  - pillar-to-pillar imports only through `interface`: M2.3, when a second pillar exists;
  - `runner` imports only `core` and the SDK: M2.7 (partly enforced already: `runner` sits just above `core` in the layers contract, so it cannot import anything higher and `core` cannot import it);
  - `services.packages` never reads privacy class P tables: M2.3.
- **Event appends are serialised** by one advisory lock, which is fine for a single-user local application. Record events as the last step of a transaction, and never hold the transaction across a model call.
- **Deferred from the M2.1 final review** (none is blocking; each names the milestone that should take it):
  - D1: redaction gaps (`redaction.py`): hyphenated keys (`x-api-key`, `set-cookie`), camelCase keys (`accessToken`, `clientSecret`), `sk-ant-` mid-string, and credentials in URLs (`://user:pass@`). Events are append-only, so a leaked secret persists into backups. M2.2, early (before any API key is in the process).
  - D2: `replay()` re-validates stored rows with the write-time patterns (`bus.py`), so one non-matching row makes every replay that reaches it raise. Later (build the model without validation on read, or add a matching CHECK in a future revision).
  - D3: health-check failures are not logged (`engine.py`). Log the exception class name at WARNING, never the message. M2.9 (API) or earlier.
  - D4: the `alembic.ini` logging sections are dead (`env.py` never calls `fileConfig`), so `alembic upgrade` prints nothing. With migration 0002.
  - D5: `agentos serve` run outside the repository root says "Run scripts/init-env.sh" even when `.env` exists at the root (`.env` is read from the current directory). A message improvement, later.
- **Future improvement, F5: bare `import agentos` from `core`.** The layers contract stops `core` importing any listed layer (including `runner`), but not the bare package `agentos`. Not added in M2.1. The verified recipe: a `forbidden` contract with `source_modules = ["agentos.core", "agentos.core.**"]`, `forbidden_modules = ["agentos"]` and `as_packages = false`; or `forbidden_modules = ["agentos.*"]` to also cover future subpackages.
- **`/api/health` has no authentication.** It is safe only because the server binds to `127.0.0.1` and checks the `Host` header. Authentication for the real API is M2.9.
- **Unverified SDK behaviour, to check early (the SDK-in-container probe in M2.2, then M2.7):**
  - how package Skills load when `setting_sources=[]`;
  - the SDK's bundled CLI binary running in a linux/arm64 container through the gateway;
  - response streaming through the relay;
  - the Bedrock, Vertex and Foundry provider paths through the gateway.
- **`max_budget_usd` is a client-side estimate** and can overshoot. The gateway's hard limit (HTTP 402) is the real control, and it is not built yet.
- **Container isolation is not VM isolation.** Data sent to the model is bounded only by the egress allowlist. Agents can damage files inside their write scope. `fs.execute` and `fs.delete` cannot be separated from write on bind mounts. See [ISOLATION_ARCHITECTURE.md §12](ISOLATION_ARCHITECTURE.md#12-security-limitations).
- **Linux untested.** The gateway binding and `host.docker.internal` behave differently on Linux. Only macOS with Docker Desktop was probed.
- **Name collision and terms:** see open decisions 3 and 4.
- **Git author identity:** configured on this machine (checked 2026-12-14). The Phase 1 commit had set the author with per-command options.
- **Small issues deferred from the final review:**
  - `db-backup.sh` leaves a `.partial` file (mode 600, git-ignored) if `pg_dump` fails partway.
  - The `init_env` check's `stat -f %Lp || stat -c %a` fails falsely on GNU/Linux.
  - `init-env.sh` leaves an empty `.env` if `.env.example` is missing.
  - The backups directory is created before `umask 077`, so it is 755 (the dumps are 600).
  - `check_doc_links.py` makes anchors from the raw heading text, so a heading that contains a link or HTML could differ from GitHub's anchor.

## 10. Verification results

§10.1 to §10.3 were run on 2026-12-14 (Phase 1) on the development machine (Docker 29.9.3, Darwin arm64). After each run, `docker ps -a`, `docker volume ls` and `docker network ls` showed no leftover `agentos-verify` or `agentos-probe` resources. §10.4 to §10.8 are the M2.1 acceptance run on 2026-12-15 on the same machine, from the repository root on branch `m2.1-foundation`: §10.6 was run at the first acceptance; the rest was re-run for the security closeout (§10.4, §10.5, §10.9) on top of the closeout commits. The raw outputs are saved locally (not committed).

### 10.1 `bash scripts/verify-foundation.sh` (exit 0)

Phase 1 run, 2026-12-14. It was re-run for M2.1 on 2026-12-15 with the same result: 14 `PASS` lines and `ALL CHECKS PASSED`, exit 0 (§10.4).

```text
PASS link_checker_detects_broken
PASS doc_links_resolve
PASS skeleton_present
PASS init_env
PASS compose_config_valid
PASS password_required
PASS loopback_only
PASS persists_across_restart
PASS backup_restore_roundtrip
PASS restore_requires_yes
PASS paths_relative_to_caller
PASS secrets_ignored
PASS example_package_checksums
5 yaml files ok
PASS example_package_yaml_parses
ALL CHECKS PASSED
```

What the checks prove:

| Check | Proves |
|---|---|
| `link_checker_detects_broken` | The checker reports missing files and missing anchors, and ignores external links, same-page anchors, fenced code and inline code (fixture test) |
| `doc_links_resolve` | Every relative link and cross-file anchor in the repository resolves |
| `skeleton_present` | The 13 foundation files exist |
| `init_env` | `.env` is created from the example with a generated password, mode 600; an existing `.env` is never overwritten; the password is never printed |
| `compose_config_valid` | `docker compose config` accepts the file |
| `password_required` | Compose refuses to start with the empty password from `.env.example` |
| `loopback_only` | The published port is bound to `127.0.0.1` only |
| `persists_across_restart` | Data survives `down` + `up` (named volume) |
| `backup_restore_roundtrip` | A backup restores the exact data after it was changed |
| `restore_requires_yes` | Restore refuses to run without `--yes` |
| `paths_relative_to_caller` | Backup and restore resolve relative paths against the caller's directory, including paths with spaces (added by the final review; failed before the fix) |
| `secrets_ignored` | git ignores `.env`, `.env.local` and dump files, and does not ignore `.env.example` |
| `example_package_checksums` | `CHECKSUMS` verifies and lists exactly the package's files. Mutation-tested: a tampered file fails, an unlisted file fails. |
| `example_package_yaml_parses` | All 5 package YAML files parse; the manifest has `apiVersion`, `kind` and the required keys |

### 10.2 `bash scripts/probe-isolation.sh` (exit 0)

```text
PASS no_internet
PASS no_direct_host
PASS relay_reaches_host
PASS readonly_rootfs
PASS non_root
PASS no_docker_socket
ALL ISOLATION PROBES PASSED (Docker 29.9.3 on Darwin arm64)
```

Control run (earlier the same day): the internet check on Docker's default bridge network returned `REACHABLE`, so the probe can tell the difference ([ISOLATION_ARCHITECTURE.md §13](ISOLATION_ARCHITECTURE.md#13-verification-evidence)).

### 10.3 Document checks

| Check | Result |
|---|---|
| `ls docs/*.md \| wc -l` | 15 |
| `ls docs/decisions/0*.md \| wc -l` | 11 |
| Functional requirements in the PRD | 45 |
| `###` table headings in DATABASE_SCHEMA vs ownership table in CORE_PILLARS | 33 = 33, identical sets |
| `stateDiagram-v2` diagrams in AGENT_LIFECYCLE | 5 |

### 10.4 M2.1 acceptance: `scripts/check.sh` and `bash scripts/verify-foundation.sh`

Re-run on 2026-12-15 after the second security fix round; the numbers below are from that run (saved locally, not committed, each ending with its exit code, 0 for both: `closeout-acceptance/check-fix2.txt` and `closeout-acceptance/verify-foundation-fix2.txt`).

`scripts/check.sh`, in order:

```text
All checks passed!                                  # ruff check backend tests database
47 files already formatted                          # ruff format --check
Success: no issues found in 43 source files         # mypy (strict)
Analyzed 41 files, 59 dependencies.                 # lint-imports
Contracts: 3 kept, 0 broken.
============================= 335 passed in 23.91s ==============================
```

The three contracts: layers point downward (including `runner`, an optional layer just above `core`); only `infrastructure.runtime.claude` imports `claude_agent_sdk`; only `infrastructure.isolation` talks to Docker. The layers contract stops `core` importing the layers above it, including `runner`. It does not stop `core` importing the bare package `agentos` (§9, F5). The doc-link check (`scripts/check_doc_links.py .`) is part of the script and passed.

The 335 tests, by file: `integration/test_engine.py` 4, `test_event_bus.py` 14, `test_migrations.py` 13, `test_serve.py` 3; `unit/api/test_health.py` 2, `core/test_clock.py` 2, `core/test_ids.py` 4, `core/test_settings.py` 182, `events/test_event_model.py` 8, `events/test_redaction.py` 3, `test_cli.py` 7, `test_import_rules.py` 9, `test_package.py` 2, `test_secret_leak_cli.py` 36, `test_compose_env.py` 40, `test_verify_foundation_env.py` 6. Platform: Python 3.13.18, pytest 9.2.0, pytest-asyncio 1.5.0.

`bash scripts/verify-foundation.sh`: 14 `PASS` lines (the same checks as §10.1) and `ALL CHECKS PASSED`, exit 0 (counted with `grep -c "^PASS"`).

### 10.5 No leftover test containers or volumes

After the closeout runs, `docker ps -a --format '{{.Names}}' | grep -E 'agentos-(test|verify)'` and `docker volume ls --format '{{.Name}}' | grep -E 'agentos-(test|verify)'` each printed nothing (grep exit 1; `closeout-acceptance/no-leftover-containers-fix2.txt`, `no-leftover-volumes-fix2.txt`).

### 10.6 Developer database: migrate, serve, health, downgrade, upgrade

Run against the developer database (compose project `agentos`, container `agentos-postgres-1`, healthy, port 55432). `scripts/init-env.sh` printed `.env already exists; leaving it unchanged.` and did not overwrite `.env`.

| Step | Result |
|---|---|
| `docker compose up -d --wait` | container `Healthy` |
| Row counts before the downgrade (`projects`, `events`, `user_settings`) | `0 0 0` |
| `uv run alembic upgrade head` | exit 0 (already at head) |
| `uv run agentos serve` (server PIDs: uv 63306, python 63308) | `Uvicorn running on http://127.0.0.1:58780` |
| `curl -s http://127.0.0.1:58780/api/health` | `{"status":"ok","database":"ok"}`, HTTP 200 |
| Stop the server (`kill` by PID) | `kill` reported `no such process` for both PIDs and `listener check exit=1` (nothing listening on 58780) (`stop-downgrade-upgrade.txt`); the server log ends with `Shutting down` ... `Finished server process [63308]` (`serve.txt`). The saved outputs do not show why the server was no longer running when `kill` ran |
| `uv run alembic downgrade base` | exit 0 |
| `uv run alembic upgrade head` | exit 0 |
| `uv run alembic current` | `0001 (head)` |

The downgrade was run only after the three tables were confirmed empty. The developer database is left running at revision `0001 (head)`.

### 10.7 What the M2.1 tests cover

Each of these is a named test in the 335 above (see `tests/`): the empty-variable and special-character-password cases for settings; migrations up and down and `compare_metadata == []`; the append-only triggers on `events`; concurrent transactions that commit out of order, with `replay(after_id=n)` skipping nothing; `503` with the fixed body `{"status":"error","database":"unavailable"}` (within 3 s, no host in it) when the database is down (an injected dead engine, and `agentos serve` subprocesses against a closed port and against a server that accepts and never answers); the bus raising when a caller commits or rolls back the transaction inside the block; `400` for a foreign `Host` header; and `test_import_rules`, which copies the package, adds one violating module and checks that the named contract is the one that fails (and that the allowed SDK import and a `runner` import of `core` pass).

### 10.8 Raw outputs

The full command outputs are kept outside git (locally, not committed), in `.superpowers/sdd/2026-12-14-m2.1-foundation/`: the §10.6 developer-database sequence in `task-7-acceptance/`, and the security closeout runs (§10.4, §10.5, §10.9) in `closeout-acceptance/`. They were checked for secrets before they were summarised here.

### 10.9 Security closeout (database URL and TLS rules)

Each rule is covered by a named test in `tests/unit/core/test_settings.py` or `tests/unit/test_secret_leak_cli.py`, written first and run red, then green (saved locally, not committed, in `closeout-acceptance/`). First round: `red-s1-s2.txt` (51 failed, 38 passed) and `green-s1-s2.txt` (88 passed); between the two runs one existing case was removed (`hostaddr=` alone, now rejected for not naming a host) and the loopback `""` case moved to a rejection test. Review fix round: `red-fix1.txt` (29 failed, 100 passed) and `green-fix1.txt` (129 passed, exit 0). Second fix round: `red-fix2.txt` (76 failed, 144 passed, run on the unchanged round-1 code) and `green-fix2.txt` (218 passed, exit 0; two vectors that turned out not to test the rule were dropped between the runs: a raw NUL, which an environment variable cannot carry, and a percent-encoded non-ASCII host, which is accepted because SQLAlchemy does not decode hosts, so libpq receives literal ASCII). The developer database was checked read-only afterwards (`dev-db-intact-fix2.txt`: container healthy, `alembic current` at `0001 (head)`).

| Rule | Evidence |
|---|---|
| More than one raw `@` in the URL, a raw `@` in the host, the database name, `host=` or `hostaddr=`, or a raw `@` with no user name, is rejected with a message that contains no part of the URL | Password-tail vectors, the `host=` and `hostaddr=` variants and a `/` in the user name, in `test_settings.py` |
| `agentos serve` and `alembic upgrade head` / `current` / `upgrade head --sql` print neither the password nor a traceback for six such URLs (three raw-`@` positions, `host=`, `hostaddr=`, a `/` in the user name) | `test_secret_leak_cli.py` runs the real console scripts from an empty directory with the `POSTGRES_*`, `AGENTOS_*` and `PG*` variables removed: 24 tests; sample output in `cli-leak-demo.txt` (`agentos serve` exits 2, `alembic` prints `FAILED: ...`) |
| The URL must name its host (no empty entries); `service` and `servicefile` are rejected wherever the raw `?` falls, including after a raw `?` in the user name or password; query parameter names must be plain lowercase libpq keywords (`[a-z_]+`), so `+sslmode`, `%20hostaddr` and similar spellings that libpq would accept as keywords are rejected; `PGHOST`, `PGHOSTADDR`, `PGSERVICE`, `PGSERVICEFILE` in the environment are refused by name, never by value; every repeated `sslmode` must be strict; `AGENTOS_DB_HOST` may not contain `/ ? # @ ,` or whitespace | `test_settings.py`; hand check of the vectors in `manual-bypass-vectors.txt`, `libpq-vectors-fix1.txt` and `libpq-vectors-fix2.txt` |
| No other libpq environment variable changes the target host | libpq connection options and their environment variables listed from the installed libpq 18.7 (`libpq-env-check.txt`); only the four above change the host or address. `PGSSLMODE` is overridden by the URL's `sslmode`, which a remote host must have. |
| Round 2, O1: only printable ASCII (U+0020 to U+007E) is accepted in the URL (raw or percent-encoded in the user name, password, database name and every query value; raw only in the host, because a percent-encoded host is accepted: SQLAlchemy does not decode hosts, so libpq receives literal ASCII and the TLS rule still applies) and in `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` and `AGENTOS_DB_HOST`. libpq splits a value on bytes psycopg does not quote (the `0xA0` byte inside `à`, `Ġ`, `†`), which let a value inject `hostaddr`, `sslmode=disable` or `service`, and made psycopg print the password tail. The error never contains any part of the URL; the composed path names only the variable | `test_settings.py` (URL vectors V1 to V4, control characters raw and percent-encoded, composed variables, direct `Settings(...)` construction) and `test_secret_leak_cli.py` (URL and `POSTGRES_PASSWORD` cases, `agentos serve` exits 2); a guard/driver agreement test runs psycopg's own conninfo path and libpq's parser offline on every accepted legitimate form (`libpq-vectors-fix2.txt` lists each vector's guard result) |
| Round 2, O2 and the `%40` minor: the database name is checked in its raw form, so `my%40db` and `my%3Adb` are accepted and a raw `@` or `:` in it is rejected (`postgresql://us/er:SECRETq7?sslmode=require` is rejected without a fragment) | `test_settings.py` |
| Round 2, remaining minors: `docs/NEXT_PHASE_HANDOFF.md` quoted a stale test count and now quotes the `check-fix2.txt` count (289); the duplicated `u:p?w@/db` test case was replaced by `u:p?w@127.0.0.1/d`; the TLS and "every URL" claims in `LOCAL_SETUP.md` and here now hold for values as well as keys | `check-fix2.txt` |

## 11. Next milestone

**M2.2 Session Manager, M2.3 MultiAgent Manager and M2.4 Repo Manager**, the first three pillars, built in parallel. Each milestone has its own branch and worktree, keeps to its own files and migration number, and appends only its own `## M2.x` section to this document. Scope of each: [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md); the M2.2 starting point is in [NEXT_PHASE_HANDOFF.md §3](NEXT_PHASE_HANDOFF.md#3-m22-session-manager-starting-point). The three plans are drafted and reviewed and are being revised; each is committed to `docs/superpowers/plans/` on its own branch. M2.1 is complete: see §10.4 to §10.6 and §10.9 for the acceptance results.

## M2.2 Session Manager

**Status (2026-12-16):** code complete and the owner's real call passed, on branch `m2.2-session-manager` (merge commit 3d3cc19, then the whole-branch review fixes), not yet merged into `main` and not pushed. Built from the [M2.2 plan](superpowers/plans/2026-12-16-m2.2-session-manager.md): Claude did Tasks 1–3 (#1–#3), Codex Tasks 5a and 5b (#5, #6, branch `m2.2-lifecycle`), Copilot Tasks 4 and 7 (#4, #8, branch `m2.2-claude-adapter`). Claude reviewed each worker branch, including deliberately breaking each fix to confirm a test fails, and merged both.

### Scope done

- **Redaction first (D1).** Event redaction covers the M2.1 review gaps (hyphenated and camelCase keys, `sk-ant-` inside text, credentials in URLs) plus `secret_key`, `access_key`, `passphrase`, `pwd`, `credential`, `bearer`, `jwt`, secrets assigned inside prose and bare Bearer credentials. It landed before any API key could reach the process.
- **Schema.** Migration `0002` adds `sessions` and `checkpoints`. Cross-milestone references are nullable columns with no foreign key ([ADR 0013](decisions/0013-deferred-foreign-keys.md)).
- **Model interface.** `AgentRuntime`, its request, event and result types, and the scripted `FakeRuntime` (including `Hang()` for interrupt tests).
- **Claude adapter.** `ClaudeRuntime` is the only module that imports `claude-agent-sdk` (pinned `0.2.195`; an import contract enforces it). Host Sessions run with no tools, no setting sources, no MCP servers (`strict_mcp_config=True`), auto-memory disabled, a per-Session `CLAUDE_CONFIG_DIR`, and an empty working folder `<root>/sessions/<session_id>` (mode 0700, symlinks refused). The adapter and the Session Manager take the same `<root>`. The credential comes only from the process environment. Resuming an earlier SDK session is refused until M2.10.
- **Session Manager.** `start`, `wait`, `interrupt`, `checkpoint`, `suspend`, `recover_interrupted` and a read-only `session_view`:
  - Completed, failed, timed out, Cost limit reached (`budget_exhausted`) and too many turns (`failed`, reason `max_turns`) are distinct outcomes.
  - One run per Session; `wait()` is repeatable and never runs the model again.
  - Exactly one recorded outcome per Session, through a row-locked writer.
  - Terminal events carry exactly the Session id, role, status, reason, checkpoint id, cost and turns.
  - Checkpoints get increasing, unique sequence numbers, and ask the Repo Manager snapshot port when the Session has a worktree.
  - A Session moves from `starting` to `active` when its run begins; `session.started` and `session.checkpointed` carry the Session id and role.
  - Suspend checkpoints first.
  - Recovery marks stale `starting`/`active` Sessions as interrupted and skips the ones this manager is still running.
- **Owner-only checks.** An opt-in real-call test, and an opt-in SDK-in-container probe whose local proxy holds the key and forwards only `POST /v1/messages` and `/v1/messages/count_tokens`.

### Commands and results

Run on 2026-12-16 after the whole-branch review fixes (Docker 29.9.3, Darwin arm64), with a separate test stack (`AGENTOS_TEST_COMPOSE_PROJECT`, `AGENTOS_TEST_DB_PORT`, `AGENTOS_VERIFY_COMPOSE_PROJECT`, `AGENTOS_VERIFY_DB_PORT` exported):

| Command | Result |
|---|---|
| `bash scripts/check.sh` | exit 0. ruff and ruff format clean, mypy clean, import contracts 3 kept, doc links OK, pytest **410 passed, 1 skipped** (the opt-in real call) |
| `bash scripts/verify-foundation.sh` | `ALL CHECKS PASSED` |

### Owner's real call (#4, plan Task 4 Step 6)

**Passed** (owner, 2026-12-16, own terminal, key exported only for that run):
`AGENTOS_RUN_REAL_MODEL_TESTS=1 AGENTOS_TEST_MODEL=claude-opus-5-5 uv run pytest tests/integration/test_claude_runtime.py -v -s`

| Result | Cost | Latency | Model | SDK |
|---|---|---|---|---|
| PASSED (structured output returned and checked) | `cost_usd=0.005953` | `latency_ms=7510` | `claude-opus-5-5` | `claude-agent-sdk` 0.2.195 |

The test's Cost limit is $0.10 with 3 turns. The cost is recorded, not asserted under the limit, because the SDK can overshoot.

### SDK-in-container probe (#8, plan Task 7)

**Passed** (owner, 2026-12-16, own terminal): `AGENTOS_PROBE_SDK_CONTAINER=1 bash scripts/probe-sdk-container.sh`

| Result | `stream_chunks` | `latency_ms` | `stream_gap_ms` | Image | SDK |
|---|---|---|---|---|---|
| PASSED | 22 | 2108 | 965.719 | `python:3.13-slim` (linux/arm64) | `claude-agent-sdk` 0.2.195 |

The gap of almost one second shows real streaming, not a buffered reply. The proxy forwarded two `POST /v1/messages` (200) and refused the CLI's `HEAD /api/hello` (403). The key stayed on the host: the container received only the proxy URL and a one-time proxy token.

Two earlier runs that day found two probe bugs, both fixed with tests before this run: the proxy's port file had no final newline, so the probe exited silently (5d68c7b); and the container's stdin was closed, so the SDK never ran but the probe still printed "passed" (7beaa69). The probe now fails unless the container prints its measurement.

Known noise: after the result the SDK prints `RuntimeError: aclose(): asynchronous generator is already running`. The probe stops reading at the result, and the SDK complains while closing its generator; the exit code and the measurement are unaffected.

### SDK pin re-check

PyPI checked on 2026-12-16: `claude-agent-sdk` 0.2.195 (uploaded 2026-12-15) is the latest release. It adds these packages to `uv.lock`: attrs 26.1.0, cffi 2.1.1, cryptography 51.0.1, httpcore2 2.18.1, httpx2 2.18.1, httpx2-jsfetch 1.0, jsonschema 4.26.0, jsonschema-specifications 2025.9.1, mcp 2.3.0, mcp-types 2.3.0, pycparser 3.12, pyjwt 2.15.1, python-multipart 0.0.34, pywin32 312 (Windows only), referencing 0.37.0, rpds-py 2026.9.1, sniffio 1.3.1, sse-starlette 4.0.1 and truststore 0.10.5.

### Whole-branch review (plan Task 6 Step 4)

Two fresh reviewers checked the branch against `main`: one against the coding standards, one against the plan, the spec and issues #1–#8. All of the plan's checks passed:
- the redaction commits come before the first commit that adds the SDK;
- scope stayed M2.2;
- contract amendments A1–A16 hold;
- no `test_migrations.py` or `conftest.py` was edited;
- the claims in this section match the code and the outputs above.

Fixed, each with a failing test first:
- a Session never became `active`;
- `session.started` and `session.checkpointed` lacked `session_id` and `role`;
- the terminal event sent `turns` as a string;
- `resume_sdk_session_id` was silently ignored;
- the real-call test imported the undeclared `jsonschema`;
- the probe's gate and missing-Docker paths had no tests;
- the package root re-exported the implementation (contract A13);
- the probe proxy's imports were unsorted.

Recorded in the plan instead: the switch from unit to integration tests for the Session Manager, and the owner's change of executor.

### Deviation from SECURITY.md §5

**M2.2 host Sessions use the API key directly in the AgentOS process, with no Agent Gateway until M2.7** ([SECURITY.md §5](SECURITY.md#5-credentials-management)). The key is read from the process environment, and the SDK passes it to the Claude CLI subprocess it starts.

### Deferred foreign keys (ADR 0013)

`sessions.agent_instance_id` and `sessions.workspace_id` get their links in revision `0005` at the M2.2–M2.4 integration. `sessions.task_id` gets its link in M2.6, `sessions.grant_id` in M2.7 and `sessions.allocation_id` in M2.8. Until then each is a nullable `uuid` with no foreign key.

### Known limits

- **The CLI inherits the whole AgentOS environment** (security review finding A2). The SDK can override inherited variables but not remove them. With no tools, the model cannot read them, but an inherited `ANTHROPIC_BASE_URL` or proxy variable decides where the key is sent. **Required before M2.7:** an allowlisted environment.
- **Usage is written only at the terminal outcome** (cost, turns, tokens). A crash loses the in-flight figures, and stale recovery records cost 0.
- **Checkpoints store no SDK session id yet.** The id is known only from the run's result.
- **Checkpoint content is a placeholder.** `transcript_ref` is always `transcript.jsonl`, which nothing writes in the Session folder yet, and `progress` is fixed text, until Sessions report real progress.
- **No startup recovery or resume.** Nothing calls recovery at startup, and resuming from a checkpoint is M2.10.
- **Run state stays in memory.** The Session Manager keeps each Session's run task and state in memory for its own lifetime.
- **One permissions case is untested.** Resetting a pre-existing `sessions` folder to 0700 has no test of its own; a newly created folder is 0700 and is tested.
- **The probe is loosely sandboxed.** Its container installs the SDK with `pip` at run time (no hashes), with default privileges and full network (security review finding P3). This is acceptable for a one-off probe the owner runs.
- **Refactors deferred until after the demo.** These review suggestions change no behaviour, so they wait until after the 2026-12-18 demo:
  - one shared usage type;
  - helpers for the latest checkpoint, the Session folder layout and the adapter's result;
  - a single status map;
  - renaming the implementation class;
  - removing the probe proxy's extra HTTP method handlers;
  - reading the SDK version in the probe from `pyproject.toml`.

## M2.3 MultiAgent Manager

**Status:** implementation and acceptance complete on the local `m2.3-multiagent-manager` branch. This branch is based on `1338ea6689e537efe8d9f1fdaeb88f7345060e91`, the merge-base with `main`; it has not been merged or pushed. Per the shared-file contract, this section is the only M2.3 change to this document; the global milestone summary remains for the controller to reconcile at integration.

The milestone implements package validation and approved staged installation, Agent version registration, deterministic Roster proposals and recruitment, fixed-concurrency admission, atomic assignment/release, and deterministic WorkerSpec assembly and retirement. Packages are statically checked not to import private storage models or name class-P tables in `text()` SQL. WorkerSpec uses the abstract model tier; concrete model mapping remains outside M2.3.

**Verified commands** (all run with the isolated M2.3 test and verification Compose project/port variables):

| Command | Result |
|---|---|
| `uv run pytest tests/unit/pillars/multi_agent_manager tests/unit/services/packages tests/integration/test_m23_migrations.py tests/integration/test_multi_agent_manager.py -q` | 71 passed |
| `bash scripts/check.sh` | All checks passed; 406 tests passed |
| `bash scripts/verify-foundation.sh` | `ALL CHECKS PASSED` |

Migration `0003` upgrades and downgrades successfully on a fresh test database; all 6 tests in `tests/integration/test_m23_migrations.py` pass. On this branch it descends from `0001`, as required by the parallel-development contract; the controller re-chains it during integration.

**Deferred foreign keys:** M2.3 uses FKs only to M2.1 `projects` and its own Agent/package tables. `events.task_id`, `events.agent_instance_id`, and `events.session_id` remain unbound UUIDs; the Task, Agent instance, and Session links are deferred to the controller's link migration `0005` or the owning milestone, per ADR 0013. No FK is added to another parallel Pillar's tables.

**Admission until M2.8 (controller ruling 2026-12-16):** admission is the in-transaction fixed-concurrency policy. Inside the assignment transaction, after the project advisory lock, the manager counts `working` instances and calls the pure `decide_admission(request, working_count, project_limit)`. The limit is `project_max_concurrency` or 3. `ResourceRequest`, `AdmissionDecision` and the `ResourceAdmission` Protocol are unchanged and not implemented in M2.3; the Resource & Device Manager takes over `request_admission` in M2.8. The policy returns only `launch` or `queue`; `reject` comes from the manager when no enabled active version exists for the role, and `reduce` first appears with the M2.8 resource model. So the plan's `test_reject_reduce_and_queue_decisions_preserve_instance_state` became `test_queue_decision_preserves_request_and_has_no_allocation`, and the reject path is covered by `test_assignment_skips_other_roles_and_disabled_versions`.

**Controller review (2026-12-16):** `scripts/check.sh` 406 passed (3 import contracts kept) and `verify-foundation.sh` passed, re-run on review ports. 58 of the plan's 60 test names exist; the other two are covered as described above and in Task 4b. Four protections were broken on purpose and each failed its tests: no advisory lock (2 failed), a trigger that allows content edits (1 failed), installing without validating the staged copy (1 failed), and the packages service importing a class-P model (1 failed).

**Open decisions and deferrals:** the per-role concrete model mapping/host-mode decision remains open (see §7, decision 7); M2.6 owns tier-to-model mapping. Availability tracking (failure counts, budget exhaustion, disabled-version suspension, and replay deduplication) is deferred. The schema's `provisioning` default is retained as specified in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md); M2.3 recruitment explicitly creates `idle` instances, and provisioning lifecycle belongs to M2.7.

## M2.4 Repo Manager

### Scope and completed work

This branch implements the Repo Manager Pillar: a hardened host Git boundary; repository and workspace schema; inspection and project preparation; isolated per-Task Worktrees; snapshots, scope reports, diffs, and overlap queries; Integration; approval-gated Delivery; Worktree removal; and startup reconciliation. Inspection reports dirty-file facts, while preparation refuses a dirty repository. The Repo Manager does not run project code, tests, builds, or detected commands.

### Schema and cross-Pillar integration

- Migration `0004` adds `repositories` and `workspaces` on this branch, with `down_revision = "0001"`. `workspaces.task_id` remains nullable and has no foreign key here because the Task table is owned by M2.2. As specified by ADR 0013 and the shared contract, the controller adds the `0005` link migration after M2.2–M2.4 merge; M2.6 restores the `workspaces.task_id` foreign key and `NOT NULL` constraint.
- `prepare(project_id, repo_path, base_branch, slug)` and `create_workspace(project_id, task_id, write_paths)` include the approved interface additions needed to avoid reading Master Agent tables. The controller should update the corresponding signatures in CORE_PILLARS §9 during integration.
- Delivery emits `repo.repository.delivered` with actor `repo_manager`; the controller should add the event to CORE_PILLARS §10 during integration.
- **Delivery requires the recorded checkout to be on the base branch; updating a base branch that is not checked out is not supported (controller ruling 2026-12-16).**

### Safety, limitations, and deferred work

- The Git runner ignores system Git configuration and disables hooks, fsmonitor, pagers, prompts, signing, external diff, and textconv. The user's global Git configuration remains enabled. Global-config filters and merge drivers, including Git LFS filters, may run during checkout and `git add`; this is an accepted risk.
- Inspection does not yet detect languages, package managers, or test/lint/build commands. Detection is deferred; the Repo Manager never executes those commands.
- Removing a Worktree retains its task branch. Reconciliation deletes only orphan task branches already merged into Integration; unmerged or checked-out orphan branches are retained and reported. Deleting retained task branches when a Project is completed or cancelled belongs to M2.6.
- Worktree removal is non-forced: Git refuses removal when the Worktree has uncommitted or untracked changes, preserving those files and leaving the stored workspace active. The caller must snapshot or otherwise resolve the changes before retrying removal.

### Verification and review

- `uv run pytest tests/unit/pillars/repo_manager/test_reconcile.py -q`: 8 passed. The PostgreSQL removal persistence test passed; the follow-up untracked-change regression tests passed (10 snapshot tests; 18 combined reconciliation and snapshot tests).
- Final `bash scripts/check.sh`: exit 0; **397 passed**, Ruff formatting/lint, strict mypy, and all three import contracts passed.
- Final `bash scripts/verify-foundation.sh`: **ALL CHECKS PASSED**.
- The Standards-axis review found no significant standards issues. The Spec-axis review found that untracked files were omitted from scope, diff, and overlap queries; `GitRunner` now includes non-ignored untracked paths and their diff contents, covered by regression tests. The review also found this status section missing; this section resolves that finding.
- A separate review suggested force-removing dirty Worktrees. That change was not made because it could discard unsaved Task changes; a regression test verifies Git's refusal preserves the Worktree, branch, active row, and files.

## M2.2–M2.4 integration (controller, 2026-12-16)

**Status:** M2.3 and M2.4 merged into `main` after M2.2, in the contract's order (#31, #32; owner-approved).

- **Merges:** shared files union-merged in merge order: `models.py` (M2.2, M2.3, then M2.4 blocks; imports added only inside the SQLAlchemy list), this document (one section per milestone), and `uv.lock`, regenerated once with `uv lock` (adds only `types-pyyaml`).
- **Migrations:** `0003` re-chained after `0002`, and `0004` after `0003`, each with its ancestry test updated. Link revision `0005` adds `sessions.agent_instance_id → agent_instances` and `sessions.workspace_id → workspaces`, both `ON DELETE SET NULL` (ADR 0013), with the same keys in the models. Tests in `tests/integration/test_link_migrations.py`. The remaining deferred links are M2.6–M2.8's (ADR 0013 table). M2.5 starts at `0006`.
- **Tests adjusted for the new keys:** the Session Manager integration tests now create a real Agent, version and Specialist instance per Project (and a real Workspace where one is used), because `sessions` can no longer point at ids that do not exist. The M2.4 migration test now checks that the database is at `0004` after upgrading to `0004`, instead of requiring `0004` to be the newest revision.
- **Exact table list restored:** `test_migrations.py::test_upgrade_creates_tables` asserts the exact 13 tables at `head` (contract A1).
- **Import rule:** a fourth import-linter contract keeps the Pillars independent except through each other's `interface` modules (CORE_PILLARS §2 rule 6). Checked both ways: importing another Pillar's `manager` breaks it; importing its `interface` does not.
- **CORE_PILLARS updated:** the task-context port and `project_max_concurrency` and the stand-in admission policy (§8); the `inspect`, `prepare` and `create_workspace` signatures, the `repo.repository.delivered` event and the Delivery checkout rule (§9); the event catalogue rows for `repo.repository.delivered` and `packages.installation.completed` (§10).
- **Known gap (follow-up):** the Repo Manager does not yet emit `repo.repository.prepared` or `repo.workspace.created`, which CORE_PILLARS §9 lists. The M2.4 plan did not include them.

## M2.5 Feedback Agent

### Scope and completed work

This branch implements the Feedback Agent Pillar (`backend/agentos/pillars/feedback_agent/`), built by Claude task by task (issues #33–#42), from the design in [docs/superpowers/specs/2026-12-16-m2.5-feedback-agent-design.md](superpowers/specs/2026-12-16-m2.5-feedback-agent-design.md):

- `evaluate(request)`: scope report and diff from the Repo Manager, pure diff checks, the requested checks through a `CheckRunner` port, one tool-free `feedback_review` Session through the Session Manager, and a verdict from the fixed rules in a pure function (CORE_PILLARS §7).
- Check runner port in `backend/agentos/infrastructure/checks/` with `FakeCheckRunner`. A crashed check is run once more; a failed check has only its failed tests re-run once; a pass on that re-run is `flaky` and does not count.
- Diff checks: a likely secret in an added line is `needs_changes` with the flag `forbidden_content`. The finding names the file and the rule, never the text. The secret rules moved from `services/packages/validator.py` into the public `agentos/core/secret_patterns.py`, shared by both; the M2.3 package tests stay green.
- Replay by `(task_id, attempt)`: a stored verdict other than `error` is returned as is; the same key with another commit raises `EvaluationConflictError`; a stored `error` is evaluated again and its row replaced, so an evaluator break never uses up the Specialist's attempt.
- `record_human_feedback` and `evaluation_view`. Each evaluation and each human feedback is stored with its event in one transaction.

### Schema

- Migration `0006` (`down_revision = "0005"`) adds `evaluations` and `human_feedback`. `evaluations.workspace_id` → `workspaces` ON DELETE SET NULL and `evaluations.agent_version_id` → `agent_versions` ON DELETE RESTRICT. Tests in `tests/integration/test_m25_migrations.py`.
- **Deferred link:** `evaluations.task_id` is `NOT NULL` with no foreign key until M2.6 creates `tasks` (ADR 0013 table row). `human_feedback.target_id` is polymorphic and never gets one.

### Controller calls (rulings made while building)

- `EvaluationRequest` gains `project_id`, `agent_version_id` and `evaluated_commit`; `EvaluationResult` gains `flags` (CORE_PILLARS §4 updated).
- Review outcomes: invalid output is retried once, then checks only with `review_unavailable`; an exhausted budget gives the same; a review Session that ends `failed`, `timed_out` or `interrupted`, or a Session Manager error, is `error`.
- The review is skipped when the evaluator already broke, when the scope is violated, and when the diff holds forbidden content. In the last case a likely secret never reaches the model or a stored Session.
- The review Session sets no `workspace_id`, so a suspend can never snapshot the Workspace.
- A crash during the failed-test re-run counts as a crash, not as a persistent failure.
- Optional checks: a failure is an informational finding; two crashes give `check_unavailable`, not `error`.
- The review prompt carries every changed path and at most 200 KiB of diff, flagged `diff_truncated` beyond that.
- `EvaluationRequest` refuses repeated acceptance criteria and repeated check names. `evaluations.attempt` has `CHECK attempt >= 1`.
- CORE_PILLARS §7 now records the forbidden-content rule, the flags and the review outcomes; §10 adds `attempt` to the started payload and `flags[]` to the completed payload.

### Deferred

- Real check containers and real review model calls: M2.7. Until then the check runner is `FakeCheckRunner` and review Sessions run on `FakeRuntime`.
- A review Session with `Read`, `Grep` and `Glob` on a read-only Workspace mount: M2.7, with container Sessions.
- Detecting a project's check commands: the caller passes them (detection was deferred in M2.4).
- Mapping model tiers to models: the review model is a constructor parameter until M2.6.

### Verification

- End-to-end tests (`tests/integration/pillars/feedback_agent/test_feedback_agent.py`) use a real Repo Manager on a hostile fixture repository, a real Session Manager on `FakeRuntime`, scripted checks and real PostgreSQL. They cover all four verdicts, a flaky test re-run once, human feedback and its event, the evaluation view, no secret text in the stored evaluation, events or Sessions, and a Workspace left unchanged by evaluation.
- `uv run pytest tests/unit/pillars/feedback_agent tests/integration/pillars/feedback_agent -q`: 62 passed.
- `bash scripts/check.sh`: exit 0; **625 passed, 1 skipped** (the opt-in real-model test), with Ruff, strict mypy and the import contracts.
- `bash scripts/verify-foundation.sh`: **ALL CHECKS PASSED**.
- `python3 scripts/check_doc_links.py .`: no broken links.

### Final review

A fresh reviewer read the whole branch. Four findings were fixed, each with a regression test that failed first:

- The secret scan missed real git diffs: quoted (non-ASCII) paths and added lines starting with `++`. It now reads file headers only before the first `@@`, unquotes paths, and fails closed when a secret's file cannot be named.
- Check summaries are stored with any likely secret replaced by `[redacted: likely secret (<rule>)]`.
- Deleting or renaming away a `.env` file is no longer forbidden content; adding or changing one still is.
- Two evaluations of the same new attempt at once: the second gets the stored result (or `EvaluationConflictError` at another commit) instead of a database error.

Deferred minors: binary changes are not detected in `--binary` diffs, and their patch data counts toward the 200 KiB review limit; line numbers after `\ No newline at end of file` are off by one; a crash during the failed-test re-run is not retried; database errors in `evaluate` raise rather than return `error`; a replaced `error` row keeps its old `created_at`.

## M2.5.1 Provider and runtime seam

### Neutral runtime contract (issue #57, 2026-12-17)

ADR 0014 point 3, backward compatible, no second runtime adapter:

- **`RuntimeRequest`** now carries `provider`, `runtime`, `state_dir` (was `config_dir`) and `resume_ref` (was `resume_sdk_session_id`). **`RuntimeResult`** carries `runtime_session_ref` (was `sdk_session_id`). Usage keeps its one provider-neutral token shape.
- **Every `AgentRuntime`** declares `provider_id` and `runtime_id`:
  - `ClaudeRuntime` is `anthropic` / `claude-agent-sdk`, and it refuses a request for another provider or runtime before any SDK call.
  - `FakeRuntime` is `fake` / `fake` unless a test names the runtime it stands in for.
- **The Session Manager**:
  - records the provider and runtime on every Session;
  - names each Session's state folder by runtime id (`<root>/sessions/<id>/claude-agent-sdk`, previously `.../claude`; old folders are left alone, since nothing reads them before M2.10);
  - returns the ids and `runtime_session_ref` in `SessionResult` and `session_view`.
- **Migration 0007**:
  - renames `sdk_session_id` to `runtime_session_ref` on `sessions` and `checkpoints`;
  - adds `sessions.provider` and `sessions.runtime` (NOT NULL; existing rows backfilled as `anthropic` / `claude-agent-sdk`) and `sessions.resume_ref`.

  The downgrade restores the old names and values.
- **New import-linter contract:** no Pillar imports a concrete runtime adapter (`agentos.infrastructure.runtime.claude`). A planted import was shown to break it.

### Deferred (accepted by the owner, 2026-12-17)

- The import contract names only `agentos.infrastructure.runtime.claude`. Each new adapter (Codex runtime, OpenAI provider in M2.7b) is added to it.
- `resume_ref` is never written, and `ClaudeRuntime` refuses it, until resume is built in M2.10.
- There is no separate usage-mapping type: the four token fields are already provider-neutral.
- Interrupted Sessions, and checkpoints taken mid-run, store no `runtime_session_ref`; M2.10 must capture it before resume can use it. This behaviour predates the change.
- `AGENT_LIFECYCLE.md` and `CORE_PILLARS.md` were edited (field rename only), outside the ticket's listed docs.

Verification: `scripts/check.sh` with an isolated test stack (`AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-t01`, `AGENTOS_TEST_DB_PORT=55471`); results in the PR description. The opt-in real-call test (`tests/integration/test_claude_runtime.py`) was updated to the new names but not run; the owner runs it.
- #59: Agent package validation and local installation accept v1alpha2 and remain compatible with v1alpha1.

- Issue #60 adds OpenAI `sk-` credential redaction to events and shared secret scanning.

### Runtime capabilities and refusal (issue #58, 2026-12-17)

ADR 0014 points 4–5, no migration and no dependency:

- **Runtime capability contract:**
  - `RuntimeCapabilities` in `infrastructure/runtime/model.py` declares `providers`, `structured_output`, `built_in_tools`, `mcp`, `per_tool_permissions`, `hard_budget`, `resume` and `environments` (`host` / `container`), with `supports(feature)` and `runs_in(environment)`.
  - Provider names must be non-empty, non-blank and have no surrounding whitespace; an empty provider set is rejected.
  - `AgentRuntime.capabilities` exposes it on the port.
  - `ClaudeRuntime` declares `anthropic`; `structured_output` and `hard_budget` are true, `built_in_tools`, `mcp`, `per_tool_permissions` and `resume` are false, and it runs in `host` only.
  - `FakeRuntime` supports every feature in `host` and `container` unless a test passes `capabilities`; its default `providers` follows its `provider_id`.
- **Session refusal:**
  - `SessionSpec.required_features` lets a caller declare features a Session needs. The Session Manager always requires `hard_budget`, the `host` environment, and that the runtime's `provider_id` is listed in `capabilities.providers`; it requires `structured_output` whenever `output_schema` is set.
  - If the runtime lacks any requirement, `SessionManager.start` records a failed Session row and one `session.failed` event with reason `unsupported_runtime_capability:<comma-separated sorted items>` — items are feature names, `host` when the host environment is unavailable, and `provider:<id>` when the runtime's provider is not declared; the whole list is sorted — no `session.started` event, no runtime call, zero spend — and returns a handle whose `wait` result is `failed` with that reason.
- **Tests:** unit tests cover supported and unsupported capabilities for `ClaudeRuntime` and `FakeRuntime`, plus provider-name validation; integration tests cover the supported case, output-schema implication, mandatory hard-budget and host checks, provider declaration, stable sorted reasons including features together with host, and refusal before the runtime is called (including a fake that fails the test if started).

Verification:
- `uv run pytest tests/unit/infrastructure/runtime -q`: 44 passed.
- `uv run pytest tests/integration/test_session_manager.py -q` (isolated test stack): 36 passed.
- `uv run pytest tests/unit -q`: 580 passed.
- `bash scripts/check.sh` (isolated test stack `agentos-test-58` / port 56058): exit 0, `712 passed, 1 skipped` (the opt-in real-model test).


## M2.6 Master Agent and core end to end

### Discovery: goal to clarifying questions (issue #62, 2026-12-17)

New Pillar `agentos.pillars.master_agent` (added to the Pillar independence contract):

- **`ProjectStateMachine`** (`state_machine.check_transition`): the edges of [AGENT_LIFECYCLE.md §2](AGENT_LIFECYCLE.md#2-project-lifecycle), nothing else. Every status change goes through it and is written with its `master.project.state_changed` event (`from`, `to`, `reason`) in one event-bus transaction (ADR 0004).
- **`start_project`**: creates the Project in `draft` (event `from: null`), inspects the repository through the Repo Manager interface, and moves to `discovery` only when it is clean; otherwise it raises `RepositoryNotReadyError` and the Project stays `draft`. Discovery then runs as a host `master` Session (no workspace, JSON-schema output, prompt `discovery-v1`); code validates the questions (at most 8, non-blank, no repeats) and stores them with `master.discovery.questions_posted`. No questions → straight to `planning`.
- **Failure:** one retry, with the refusal reason in the prompt; after two failed attempts `DiscoveryFailedError` (chained to the last session error) and the Project stays in `discovery` with no questions. `retry_discovery` runs it again; for a Project left in `draft` it re-inspects the repository first.
- **`submit_answers`**: answers and skips in any order, in one or several calls; an answer may replace a skip. Unknown, foreign or repeated question ids, or answers outside `discovery`, are rejected with no change. Once no question is open the Project moves to `planning`.
- **Migration `0008`** creates `discovery_questions`, with `skipped_at` added to the planned columns ([DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)). `tests/integration/test_migrations.py` lists the new table in its exact head set.

Differences from CORE_PILLARS §5, for the owner to accept: `retry_discovery` is new; `submit_answers` returns the `ProjectView` instead of `None`; Project creation emits `state_changed` with `from: null`. The reason a Project stays in `draft` is returned in `RepositoryNotReadyError` but not stored (no column for it in `projects`).

Not in this ticket: planning (#63); the in-process read-only MCP tools (`get_project_state`, `get_repo_inspection`) named in CORE_PILLARS §5 (the discovery prompt carries the name and goal instead); API endpoints (#78–#80).

Verification: `scripts/check.sh` with `AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-m26-06`, `AGENTOS_TEST_DB_PORT=55448`. The opt-in real-session test (`tests/integration/pillars/master_agent/test_real_discovery.py`) exists but was not run; the owner runs it with `AGENTOS_RUN_REAL_MODEL_TESTS=1`.

### Planning with validation (issue #63, 2026-12-17)

- **`propose_plan`**: runs the host `master` planning Session (`planning-v1`) with the Project goal, discovery answers and budget. Code parses `PlanDraft` and validates it before any state changes: unique task keys, non-blank fields, non-empty acceptance criteria, known dependency keys, acyclic dependency graph, write paths using the Repo Manager's repository-relative rules, and total task estimate within the Project budget.
- **Unknown capabilities** are retained in the stored Plan and returned in `flagged_capabilities`; they are never dropped.
- **Bounded re-planning**: an invalid proposal is recorded as `master.plan.validation_failed` with its reasons and sent back to the model once (two attempts by default). After the last failure `PlanningFailedError` carries the reasons and the Project stays `planning`.
- **Storage**: revision `0009` adds `project_plans`, `milestones`, `tasks` (including required capabilities, workflow suggestion, reviewer capability, estimate, retry counters and active workspace/session links) and `task_dependencies`, with the Plan's Tasks and dependency graph written together with `master.plan.proposed` and the `planning → awaiting_plan_approval` transition in one event-bus transaction.
- **Deferred**: ADR 0013's cross-owner task links are not added because existing Session/Repo/Feedback integration fixtures insert placeholder task ids at head; `workspace_id`, `session_id` and `agent_instance_id` links owned by M2.6's Task table are present.

### Capability-based recruitment and Roster per Task (issue #64, 2026-12-17)

- **`agent_versions.capabilities`** (revision `0010`, backfilled to `[role]` for existing v1alpha1 rows) stores the package capabilities; v1alpha1 packages are matched through their role, v1alpha2 packages through their declared capabilities.
- **`propose_task_roster`**: evaluates each Task's required capabilities against installed, enabled, active Agent versions. Ranking is deterministic: coverage count, then Feedback Agent evaluation history (passes, then fewer non-pass verdicts), then Model tier cost (fast < default < deep), then newest version, then version id. Already rejected versions can be excluded per Task (used by #65). Each Task gets a `TaskRosterEntry` with the chosen Specialist's capabilities and tool permissions; uncovered capabilities and the proposal's `gaps` are returned, never dropped.
- **`recruit_task_roster`** creates per-version instances for an approved task roster (capped by project concurrency), and assignment uses the Task's approved Specialist when present (falling back to capability matching or the M2.3 role path). Existing M2.3 roster and assignment tests keep their meaning.
- **`worker_spec`** no longer requires a default workflow: a v1alpha2 package without `workflows.default` (such as `frontend-developer-v1alpha2`) runs with no workflow section, or with the Task's suggested workflow when the package provides it.

### Plan, Workforce and budget approval (issue #65, 2026-12-17)

- **Proposed roster at planning**: when a MultiAgent Manager is wired, `propose_plan` calls `propose_task_roster` and persists the per-Task roster (version, chosen Agent version, capabilities, tool permissions, gaps and rejected versions) in `project_plans.roster`; gaps are shown in `PlanView` and block approval with `ApprovalBlockedError`.
- **Edits before approval**: `edit_task`, `remove_task` and `reject_specialist` are allowed only while the Plan is proposed and the Project awaits approval. Every edit is re-validated by `validate_plan` (DAG, budget, write paths, capabilities flagged), persisted with a new roster version where relevant, and recorded as `master.plan.task_edited`, `master.plan.task_removed` or `master.plan.specialist_rejected`. Removing a Task that another Task depends on, or the last Task, is refused. Rejecting the assigned Specialist excludes that version for the Task and re-runs recruitment for it.
- **Approval gate**: `decide_plan` records `master.plan.decided` and the `awaiting_plan_approval → executing` transition in one event-bus transaction, setting the Plan status to approved with its decision time/note. Only after that does it recruit the approved per-Task roster and prepare the Repo Manager integration branch. Rejection marks the Plan rejected and returns the Project to `planning`, where a new Plan version can be proposed.
- **Approval record**: `approval_record(project_id)` returns the exact `plan_id`, `plan_version`, `roster_version`, approved roster snapshot (with each Specialist's tool permissions), Project budget and estimate, and approval time/note.
- `tick()` does nothing before approval; execution scheduling is implemented in #66.

### Five Pillars end to end on FakeRuntime (issue #66, 2026-12-17)

- **`tick()`**: one deterministic scheduling step over an approved Plan. It promotes `pending` Tasks whose dependencies are `done` to `ready`, orders them by `(priority desc, ready_at asc)` while skipping Tasks whose `write_paths` overlap a running or already-selected Task, and stops dispatch on `queue`/`reduce`. A `launch` assigns a Specialist, creates or reuses its Worktree, starts a host `worker` Session through the Session Manager, snapshots the result, asks the Feedback Agent to evaluate the commit, then integrates via the Repo Manager. A `pass` marks the Task `done` and releases the Specialist; `needs_changes` increments `review_cycles` and re-dispatches up to `max_review_cycles`; a first merge conflict re-dispatches once after recording `conflict_count`, and a second conflict blocks and escalates. When every Task is `done` the Project moves to `reviewing`.
- **Budget**: tick checks the Project's cumulative `spent_usd` against `budget_usd` before dispatch, before each Task, and after each Session. Reaching it transitions `executing → paused` and records `master.project.escalated` instead of dispatching more work.
- **Events**: every Task transition emits `master.task.state_changed` (`task_id`, `from`, `to`, `reason`); dispatch emits `master.task.dispatched`; final and escalation events cover Plan/Project transitions. `on_event` reacts to a Session failure while a Task is still running.
- **End-to-end test**: `tests/integration/pillars/master_agent/test_five_pillars.py` runs description → discovery answer → Plan → approval → two dependent Tasks (real PostgreSQL, real git through Repo Manager, real Session Manager, Feedback Agent, MultiAgent Manager with the installed `frontend-developer-v1alpha2` package) on scripted `FakeRuntime` Sessions, and asserts Worktree commits reach the integration branch, evaluations pass, Sessions complete, and every state change is an event with no Task completed twice.
- **Conflict re-dispatch on real git**: after a first merge conflict the Task returns to `ready` with `workspace_id` cleared and `conflict_count += 1`. `RepoManager.create_workspace` now allows a next attempt for a Task whose previous Workspace is conflicted: it creates a fresh branch `agentos/<slug>/task-<short>-<attempt>` and Worktree path from the current Integration branch HEAD (refusing while an active Workspace exists). The next `tick()` dispatches a new worker Session in that usable Worktree; a second conflict still blocks with `merge_conflict` and escalates. If Workspace creation still fails (for example a stray branch), `tick()` catches it, releases the Specialist, blocks the Task and escalates instead of raising. Covered by `tests/integration/pillars/master_agent/test_conflict_redispatch.py` and `tests/unit/pillars/repo_manager/test_lifecycle.py`.

### Review fixes for #65 and #66 (2026-12-25)

- **One tick per Project**: `tick()` holds a PostgreSQL session-level advisory lock for the Project (on one AUTOCOMMIT connection, so no transaction stays open while Sessions run). A second caller returns at once with `reason="another tick is running for this Project"`, so two ticks cannot dispatch the same Task.
- **Compare-and-set Task saves**: every Task transition saves only if the stored status is still the one read (`save_task(..., expected_status=...)`, row locked), otherwise `TaskChangedError` and nothing is written. After a Session ends, `tick()` re-reads the Task; if `on_event` already blocked it, its decision and its Specialist release stand. Covered on fakes and on PostgreSQL (`test_store_guards.py`).
- **Provisioning after approval is retried**: `decide_plan` commits the approval, then recruits the Workforce and prepares the repository. Each step is stamped on the Plan when it finishes (`project_plans.workforce_recruited_at`, `repository_prepared_at`, revision `0011`). A failure records `master.project.escalated`, raises `ProvisioningFailedError` (the approval stands, the Project stays `executing`), and the next `tick()` retries only the unfinished step before dispatching anything.
- **Findings reach the next attempt**: a `needs_changes` verdict stores its open findings on the Task (`tasks.review_findings`; `met`, `passed` and `info` findings are left out, at most 20), and the next worker prompt lists them. A merge conflict stores a line naming the conflicted files. Integration clears them.
- **Worker budget**: a worker Session's budget is the Task estimate (or the default), capped by what is left of the Project budget.
- Still open: discovery and planning Session costs are not added to `spent_usd`; `tick()` waits for each Session in turn (fine on FakeRuntime, to revisit for M2.7); a Worktree created just before a failed Session start stays active.
