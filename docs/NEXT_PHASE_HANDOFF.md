# Next Phase Handoff: Phase 2, Milestone M2.1

- **Written:** 2026-12-14, at the end of Phase 1.
- **Next action:** execute the **M2.1 Foundation** plan, [2026-12-14-m2.1-foundation.md](superpowers/plans/2026-12-14-m2.1-foundation.md) (written 2026-12-14, not started; no code exists yet). It turns §3 below into 8 test-first tasks. **Execute it subagent-driven** (owner's choice, 2026-12-14) with the `superpowers:subagent-driven-development` skill: a fresh implementer and a fresh reviewer per task.

## 1. Before changing anything

1. Read [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md): what exists, what was verified, known issues.
2. Inspect the actual repository (`git status`, `ls`). Do not trust this document over the files.
3. Run `bash scripts/verify-foundation.sh`. It must print `ALL CHECKS PASSED`. If it does not, fix that first.
4. Read in this order:
   1. [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md);
   2. [CORE_PILLARS.md](CORE_PILLARS.md);
   3. [ISOLATION_ARCHITECTURE.md](ISOLATION_ARCHITECTURE.md);
   4. [RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md);
   5. [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md);
   6. [AGENT_LIFECYCLE.md](AGENT_LIFECYCLE.md);
   7. [SECURITY.md](SECURITY.md);
   8. the ADRs in [decisions/](decisions/README.md).
5. **Never restart the project or redo completed work** because a new prompt arrived. Continue from the status document.

## 2. Decisions not to reopen without a new ADR

- Modular monolith, one host process ([ADR 0001](decisions/0001-modular-monolith.md)).
- PostgreSQL 18 in Docker, psycopg 3, no SQLite, app-generated UUIDv7, `text` + `CHECK` ([ADR 0002](decisions/0002-postgresql-in-docker.md)).
- The Claude Agent SDK behind `AgentRuntime`; API-key or provider auth only (no claude.ai login); `setting_sources=[]`; per-session `CLAUDE_CONFIG_DIR`; Python 3.13 ([ADR 0003](decisions/0003-claude-agent-sdk-runtime.md)).
- Deterministic orchestration: models propose, code decides; no SDK subagents as the workforce ([ADR 0004](decisions/0004-deterministic-orchestration.md)).
- Five pillars; specialists are data; commands down, events up; single-writer tables ([ADR 0009](decisions/0009-five-core-pillars.md)).
- A container execution plane. Credentials only in the gateway. An internal network plus relay. No Docker socket in containers. Agents have no git ([ADR 0010](decisions/0010-container-isolated-execution-plane.md)).
- The Resource & Device Manager is shared infrastructure, not a pillar. Admission sums allocated limits ([ADR 0011](decisions/0011-resource-and-device-manager.md)).
- **Owner priority (2026-12-14):** build the five pillars first. The only specialist in Phase 2 is the reference `frontend-developer` package until M2.12, and until M2.7 specialists run only against `FakeRuntime` ([DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md#phase-2-local-agentos-core)).
- Private and community separation by construction ([ADR 0006](decisions/0006-private-and-community-experience-separation.md)). The package format with `CHECKSUMS` ([ADR 0007](decisions/0007-agent-package-format.md)). The Hub is separate and never executes ([ADR 0008](decisions/0008-community-distribution-via-hub.md)).

## 3. M2.1 Foundation: exact starting steps

The step-by-step plan is [2026-12-14-m2.1-foundation.md](superpowers/plans/2026-12-14-m2.1-foundation.md). Package versions were re-checked on PyPI on 2026-12-14 (unchanged; `hatchling` 1.33.0 and `import-linter` 2.17 chosen). The `events` trigger design and the import-linter contract syntax were probed on 2026-12-14. Follow the plan; this section is the summary.

**Prerequisites: done (2026-12-14).** `uv` 0.13.15 was installed with Homebrew, and Python 3.13.18 with `uv python install 3.13`. The host default Python stays 3.15.2; always use the uv-managed 3.13. Phase 1 is committed on `main`.

```bash
# 1. Tooling: already done on this machine (shown for a new machine)
brew install uv
uv python install 3.13

# 2. Database for development
scripts/init-env.sh                  # creates .env if absent
docker compose up -d --wait
```

3. Create the root `pyproject.toml` with:
   - `name = "agentos"`, `requires-python = ">=3.13,<3.14"`;
   - a build backend that packages `backend/agentos` (for example `hatchling`; its version has **not** been checked yet, so check it on PyPI and record the choice);
   - runtime dependencies pinned to the verified versions in [SYSTEM_ARCHITECTURE.md §12](SYSTEM_ARCHITECTURE.md#12-technology-stack):
     - `fastapi==0.168.1`
     - `uvicorn==0.57.0`
     - `sqlalchemy==2.1.10`
     - `alembic==1.20.1`
     - `psycopg[binary]==3.3.10`
     - `pydantic==2.14.4`
     - `pydantic-settings==2.16.4`
     - `pyyaml==6.0.4`
   - dev dependencies:
     - `pytest==9.2.0`
     - `pytest-asyncio==1.5.0`
     - `httpx==0.29.0`
     - `ruff==0.17.7`
     - `mypy==2.4.1`
     - an import-linter (choose and version-check it; add an ADR note).

   Re-check versions on PyPI on the day: prefer the newest patch releases if they appeared. Commit `uv.lock`.

   `claude-agent-sdk` is **not** added until M2.2.
4. Create `backend/agentos/core/` (settings via `pydantic-settings` reading the variables in `.env.example`; UUIDv7; errors; clock) and `backend/agentos/infrastructure/storage/postgres/` (async engine per [DATABASE_SCHEMA.md §5](DATABASE_SCHEMA.md#5-connection-handling)).
5. Alembic setup. `database/migrations/` already contains a `README.md`, so create `alembic.ini` and `database/migrations/env.py` and `script.py.mako` by hand (or run `alembic init` into a temporary directory and move the files). Point `script_location = database/migrations`. Write the first revision: `events`, `user_settings`, `projects`, exactly as in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md), including the append-only trigger on `events`.
6. Build `agentos.infrastructure.events.EventBus` with transactional persistence ([DATABASE_SCHEMA.md §4](DATABASE_SCHEMA.md#4-transactions-and-consistency)).
7. Build `agentos serve`: FastAPI on `127.0.0.1:${AGENTOS_API_PORT}` with `GET /api/health` returning `{"status":"ok","database":"ok"}` (and `503` if the DB is down).
8. Tests:
   - `tests/unit/` for settings, ids and the event envelope;
   - `tests/integration/` running migrations up and down plus the event persistence round-trip, against an **isolated** compose project, as in `verify-foundation.sh`, so the developer's real database is never touched.
9. Add `scripts/check.sh` (ruff, mypy, pytest). Update `IMPLEMENTATION_STATUS.md` with the real outputs.

**M2.1 is done when:**
- `scripts/check.sh` is green;
- migrations go up and down cleanly;
- `/api/health` reports the database ok;
- the import-linter enforces the rules;
- `verify-foundation.sh` is still green;
- the status document is updated.

## 4. Questions for the owner

These are listed in [IMPLEMENTATION_STATUS.md §7](IMPLEMENTATION_STATUS.md#7-open-decisions-owner):
1. ~~Approve installing `uv`~~: done.
2. ~~Commit Phase 1~~: done (one local commit). A git author identity is now configured (checked 2026-12-14).
3. The final product name.
4. The legal review of the SDK's terms before any distribution.

Nothing blocks M2.1 now.

## 5. Working rules for every future phase

- Inspect `IMPLEMENTATION_STATUS.md`, this file and the repository before any change.
- Write the test first. Keep `verify-foundation.sh` green.
- Never write fictional status. Every claim needs a command and its output.
- Nothing becomes community-shareable or leaves the machine without the flows in [SECURITY.md §2](SECURITY.md#2-what-leaves-the-machine).
- Do not start Phase 3 or 4 work during Phase 2.
