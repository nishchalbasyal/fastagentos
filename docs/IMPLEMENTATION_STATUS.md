# AgentOS — Implementation Status

This document is the **source of truth** for what exists. Every claim below is backed by a file in the repository or by a command whose output is recorded in §10. Anything not listed as implemented is **planned only**.

- **Last updated:** 2026-12-14
- **Phase:** 1 (architecture and foundation): **complete**
- **Phase 2:** not started
- **Next milestone:** M2.1 Foundation ([NEXT_PHASE_HANDOFF.md](NEXT_PHASE_HANDOFF.md)); plan: [2026-12-14-m2.1-foundation.md](superpowers/plans/2026-12-14-m2.1-foundation.md), not started

## 1. Current state in one paragraph

The repository holds:
- the complete Phase 1 architecture: 15 documents in `docs/` and 11 ADRs;
- a local PostgreSQL 18 runtime in Docker Compose, loopback-only, with a required password, backup and restore scripts, and verified persistence;
- a platform probe that confirmed the Docker isolation assumptions on this machine;
- one reference agent package with integrity checksums;
- a verification script that tests all of the above.

There is **no application code yet**. That means no Python package, no API, no web app, no agents running, and no migrations. Phase 1 is committed as one commit on `main` (local only, not pushed).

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
| Python project, settings, storage, first migration, EventBus, `/api/health` | M2.1 |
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

The folders `apps/web/`, `backend/`, `database/migrations/` and `tests/` contain only a README that describes their planned contents.

## 4. Files

| Path | Purpose |
|---|---|
| `README.md`, `LICENSE` | Project overview; Apache-2.0 |
| `.env.example`, `.gitignore` | Configuration template (no secrets); ignore rules |
| `docker-compose.yml` | PostgreSQL service |
| `scripts/init-env.sh` | Create `.env` with a generated password |
| `scripts/db-backup.sh`, `scripts/db-restore.sh` | Backup and restore |
| `scripts/verify-foundation.sh` | Phase 1 test harness (14 checks, selective mode) |
| `scripts/check_doc_links.py` | Markdown link and anchor checker (standard library only) |
| `scripts/probe-isolation.sh` | Docker isolation platform probe |
| `docs/*.md` (15) | Architecture documents: the 11 required + `README.md`, `CORE_PILLARS.md`, `ISOLATION_ARCHITECTURE.md`, `RESOURCE_AND_DEVICE_MANAGEMENT.md` |
| `docs/decisions/` | ADRs 0001–0011 + index |
| `docs/development/LOCAL_SETUP.md` | Local setup guide |
| `docs/design/` | Owner's screen designs: 7 notes, 3 images saved (project workspace, import dialog, run activity). The Workforce, Agent library, Resources, limits-dialog, New project and Agent details images were shared in chat only and are described in text. |
| `docs/superpowers/specs/`, `docs/superpowers/plans/` | Phase 1 design and plan; the M2.1 plan |
| `agent_templates/frontend-developer/` | Reference package (13 files incl. `CHECKSUMS`) |
| `apps/web/`, `backend/`, `database/migrations/`, `tests/`, `agent_templates/` | README placeholders describing planned contents |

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

**Runtime dependencies used today:** Docker and Docker Compose, bash, Python 3 (standard library only, for the link checker), `openssl`, `shasum`. Images: `postgres:18-alpine`, `alpine/socat` and `python:3.13-alpine` (the last two only for the probe and the YAML check).

**Dependencies chosen for Phase 2:** they are not installed yet. Versions were checked on PyPI and npm on 2026-12-14. Pins are listed in [SYSTEM_ARCHITECTURE.md §12](SYSTEM_ARCHITECTURE.md#12-technology-stack).

## 6. Commands

```bash
scripts/init-env.sh                          # create .env (once)
docker compose up -d --wait                  # start PostgreSQL on 127.0.0.1:${AGENTOS_DB_PORT:-55432}
docker compose down                          # stop (data kept in the named volume)
scripts/db-backup.sh [dir]                   # → backups/agentos-<UTC>.dump
scripts/db-restore.sh --yes <file.dump>      # replace the database contents
bash scripts/verify-foundation.sh            # all Phase 1 checks (uses an isolated stack on port 55439)
bash scripts/verify-foundation.sh <check>…   # selected checks only
bash scripts/probe-isolation.sh              # Docker isolation platform probe
python3 scripts/check_doc_links.py [root]    # Markdown link + anchor check
```

`verify-foundation.sh` never touches the developer's own database or `.env`. It uses Compose project `agentos-verify` with a temporary env file, and removes its containers and volumes on exit.

## 7. Open decisions (owner)

| # | Decision | Blocks | Notes |
|---|---|---|---|
| 1 | ~~Approve installing `uv`~~ | done | **Approved and done 2026-12-14:** uv 0.13.15, Python 3.13.18 |
| 2 | ~~Commit the Phase 1 work~~ | done | **Approved 2026-12-14:** one commit on `main`, not pushed. No remote is configured. |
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

## 9. Known issues and risks

- **Python version.** The host default is 3.15.2, and the SDK declares support up to 3.13. Phase 2 must run under the uv-managed 3.13.18 (`requires-python = ">=3.13,<3.14"`), never the host default.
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

Run on 2026-12-14 on the development machine (Docker 29.9.3, Darwin arm64). After each run, `docker ps -a`, `docker volume ls` and `docker network ls` showed no leftover `agentos-verify` or `agentos-probe` resources.

### 10.1 `bash scripts/verify-foundation.sh` (exit 0)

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

## 11. Next milestone

**M2.1 Foundation.** Exact steps and acceptance criteria are in [NEXT_PHASE_HANDOFF.md §3](NEXT_PHASE_HANDOFF.md#3-m21-foundation-exact-starting-steps). The implementation plan is [2026-12-14-m2.1-foundation.md](superpowers/plans/2026-12-14-m2.1-foundation.md). Its prerequisites (uv, Python 3.13, a first commit) are done. `bash scripts/verify-foundation.sh` was re-run on 2026-12-14 before planning: `ALL CHECKS PASSED`.
