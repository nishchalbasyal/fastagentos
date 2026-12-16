# Next Phase Handoff: Phase 2, Milestone M2.2

- **Written:** 2026-12-15, at the end of M2.1 (Foundation).
- **State (updated 2026-12-16):** M2.1 is complete, verified and merged to `main` (b27590c, 2026-12-15). See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) §10.4 to §10.6 for the acceptance results.
- **Next action:** build **M2.2 Session Manager, M2.3 MultiAgent Manager and M2.4 Repo Manager in parallel**, each on its own branch and worktree. Their implementation plans are drafted and reviewed (not yet committed). Once approved, each plan is committed to `docs/superpowers/plans/` on its own branch, in the same test-first task format as [2026-12-14-m2.1-foundation.md](superpowers/plans/2026-12-14-m2.1-foundation.md). M2.2 runs subagent-driven (`superpowers:subagent-driven-development`: a fresh implementer and a fresh reviewer per task), as the owner confirmed on 2026-12-15. The shared rules for the three branches and the coordination plan are local and git-ignored, in `.superpowers/parallel-dev/`. The rest of this document is the M2.2 starting point written at the end of M2.1.

## 1. Before changing anything

1. Read [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md): what exists, what was verified, known issues.
2. Inspect the actual repository (`git status`, `ls`). Do not trust this document over the files.
3. Run `bash scripts/verify-foundation.sh` (it must print `ALL CHECKS PASSED`) and `scripts/check.sh` (it must exit 0; 289 tests passed at the end of M2.1). If either fails, fix that first.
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

## 3. M2.2 Session Manager: starting point

The roadmap row is [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) (M2.2). The pillar's responsibilities and interfaces are in [CORE_PILLARS.md](CORE_PILLARS.md); its tables are in [DATABASE_SCHEMA.md §3.4](DATABASE_SCHEMA.md#34-session-manager-sessions-and-environments).

**What M2.2 builds** (from the roadmap):
- the `AgentRuntime` Protocol, `FakeRuntime`, and `ClaudeRuntime` on `claude-agent-sdk` 0.2.193 (add the dependency now; version re-check on PyPI first);
- the `sessions` and `checkpoints` tables (a new Alembic revision `0002`);
- host sessions with `tools=[]`, `setting_sources=[]`, a per-session `CLAUDE_CONFIG_DIR`, `output_format`, `max_turns`, `max_budget_usd`;
- the **SDK-in-container probe** `scripts/probe-sdk-container.sh`: the SDK's CLI in a linux/arm64 container reaching the model through a minimal host proxy, with streaming.

**Acceptance** (from the roadmap):
- unit tests with `FakeRuntime`: completion, failure, budget, checkpoint;
- opt-in real test: one structured-output call within a budget, with the cost recorded;
- opt-in probe passes (this retires the biggest isolation risk early);
- a measured cost and latency note in the status document.

**What M2.1 left for you to use:**
- `agentos.core`: `Settings` (`load_settings()`), UUIDv7 `new_id()`, errors, clock. `.env` is read from the current directory, so run from the repository root.
- `agentos.infrastructure.storage.postgres`: the async engine and the SQLAlchemy models for `projects`, `events`, `user_settings`.
- `agentos.infrastructure.events`: `EventBus`. One transaction per state change: write the state and call `record` for its event in the same transaction, and record events as the **last** step (the append lock is held until commit). The bus owns the transaction: never commit or roll back `tx.session` yourself and never record inside `begin_nested()` (it raises `AgentOSError`).
- Alembic: revision `0001`, `alembic.ini`, `database/migrations/`. Add `0002`; never edit `0001`. Tests check `compare_metadata == []`, so models and revision must agree.
- Tests: `tests/integration/conftest.py` provides an isolated database (compose project `agentos-test`, port 55440). Integration tests are marked automatically. Test code is fully typed (mypy strict covers `tests/`).
- Import rules ([ADR 0012](decisions/0012-python-tooling-and-ids.md)): `claude_agent_sdk` may be imported only in `agentos/infrastructure/runtime/claude/`; the layers contract already names `pillars`, `services` and `infrastructure.runtime`. Add the new modules inside those packages.

**Decide while writing the M2.2 plan:**
- **Foreign keys to tables that do not exist yet.** `sessions` references `tasks`, `agent_instances`, `execution_grants`, `resource_allocations` and `workspaces`, which belong to M2.3 to M2.8. The docs say each milestone adds its own tables, but do not say how to handle these references. Options: create the columns without the foreign keys now and add them in the owning milestone's revision, or create the referenced tables early. Record the choice in an ADR.
- Default model per role, host mode ([IMPLEMENTATION_STATUS.md §7](IMPLEMENTATION_STATUS.md#7-open-decisions-owner) item 7).
- Which SDK settings the real test needs, and how an API key reaches the host process without being printed or stored in `events` (the existing redaction in `agentos.infrastructure.events.redaction` is the pattern).

**M2.2 is done when:**
- `scripts/check.sh` is green;
- the roadmap acceptance above is met, with the opt-in tests and the probe actually run and their outputs recorded in the status document;
- `verify-foundation.sh` is still green;
- the status document is updated.

## 4. Questions for the owner

These are listed in [IMPLEMENTATION_STATUS.md §7](IMPLEMENTATION_STATUS.md#7-open-decisions-owner):
1. ~~Approve installing `uv`~~: done.
2. ~~Commit Phase 1~~: done (one local commit). A git author identity is now configured (checked 2026-12-14).
3. The final product name.
4. The legal review of the SDK's terms before any distribution.

Early M2.2 task: broaden the event redaction (known issue D1 in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) §9: hyphenated and camelCase keys, `sk-ant-` mid-string, credentials in URLs). It must land before any API key is in the process, because `events` is append-only and a leaked secret would persist into backups.

Nothing blocks M2.2 now, except that the first model call in the opt-in tests needs a Claude API key (or a provider credential) in the environment. Do not put it in `.env.example`.

## 5. Working rules for every future phase

- Inspect `IMPLEMENTATION_STATUS.md`, this file and the repository before any change.
- Write the test first. Keep `verify-foundation.sh` green.
- Never write fictional status. Every claim needs a command and its output.
- Nothing becomes community-shareable or leaves the machine without the flows in [SECURITY.md §2](SECURITY.md#2-what-leaves-the-machine).
- Do not start Phase 3 or 4 work during Phase 2.
