# AgentOS Phase 1 — Architecture and Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce the AgentOS architecture documents, the decision records, a verified PostgreSQL runtime with backup and restore, and the repository skeleton. Hand Phase 2 an exact starting point.

**Architecture:** Modular monolith. One local Python process (FastAPI + asyncio workers + a deterministic orchestration state machine) talks to PostgreSQL in Docker and to Claude through the Claude Agent SDK, with one SDK session per agent instance. AgentOS Hub is a separate future product, reached only through a versioned REST contract and a portable package format.

**Tech Stack:** Docker Compose v5.7, PostgreSQL 18 (`postgres:18-alpine`, 18.7), POSIX shell scripts, Python 3 standard library (one doc-link checker only), Markdown.

**Spec:** `docs/superpowers/specs/2026-12-14-agentos-phase1-design.md`. The original Phase 1 brief was supplied in conversation; its required document list and folder structure are binding.

## Global Constraints

- No application code in Phase 1: no FastAPI app, models, Alembic env, `pyproject.toml` or `package.json`.
- Every statement in `IMPLEMENTATION_STATUS.md` is backed by a command that was run, with its result.
- The repository root is `/Users/nishchalbasyal/code/AI System`. The path contains a space, so quote every path in scripts.
- PostgreSQL is published only on `127.0.0.1`. Default host port: `55432` (`AGENTOS_DB_PORT`).
- PostgreSQL 18 images keep data under `/var/lib/postgresql` (`PGDATA=/var/lib/postgresql/18/docker`). Mount the volume there, not at `/var/lib/postgresql/data`.
- No secret is committed. `.env`, `backups/` and `*.dump` are gitignored.
- Backend Python target: 3.13. `claude-agent-sdk` 0.2.193 and `pytest-playwright` 0.10.0 declare classifiers only up to 3.13; the machine has 3.15.2.
- Claude authentication: API key or Bedrock / Claude Platform on AWS / Vertex / Foundry. Never claude.ai login (Agent SDK overview: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products").
- Branding: the product is never called "Claude Code" and never mimics it. "AgentOS Powered by Claude" is allowed.
- "AgentOS" is a working name, a recorded open decision. License: Apache-2.0.
- Commit steps run only if the owner has approved committing. Otherwise skip them and leave the work uncommitted.

### Verified versions (2026-12-14, PyPI / npm / Docker Hub)

| Package | Version | Package | Version |
|---|---|---|---|
| claude-agent-sdk | 0.2.193 (py ≥3.10, classifiers ≤3.13) | react / react-dom | 19.3.1 |
| fastapi | 0.168.1 | typescript | 7.0.2 |
| uvicorn | 0.57.0 | vite | 8.4.3 |
| sqlalchemy | 2.1.10 | @vitejs/plugin-react | 6.3.1 |
| alembic | 1.20.1 | tailwindcss / @tailwindcss/vite | 4.3.5 |
| psycopg (v3) | 3.3.10 | react-router | 8.5.4 |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | @playwright/test | 1.66.0 |
| pytest / pytest-asyncio | 9.2.0 / 1.5.0 | playwright (py) / pytest-playwright | 1.66.0 / 0.10.0 |
| httpx | 0.29.0 | ruff / mypy | 0.17.7 / 2.4.1 |
| pyyaml | 6.0.4 | postgres image | 18.7 (19.0 exists; not chosen) |

### Verified Claude Agent SDK facts (code.claude.com/docs/en/agent-sdk, read 2026-12-14)

- Package `claude-agent-sdk`. It bundles a native Claude Code binary; there is no separate install on common platforms.
- Sessions: `resume`, `fork_session`, `continue_conversation`, `resume_session_at`. Transcripts default to `~/.claude/projects/<encoded-cwd>/*.jsonl`, or to `$CLAUDE_CONFIG_DIR/projects/` when that variable is set. Python supports a custom `session_store` (a `SessionStore` protocol; a Postgres example adapter exists in the SDK repo).
- Python hooks: `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `UserPromptSubmit`, `Stop`, `SubagentStart`, `SubagentStop`, `PreCompact`, `PermissionRequest`, `Notification`. `SessionStart` and `SessionEnd` are TypeScript-only.
- Permissions: modes `default`, `dontAsk`, `acceptEdits`, `bypassPermissions`, `plan`, `auto`. `can_use_tool` runs only when the permission flow reaches the prompt step, and allow rules pre-empt it.
- Custom tools: `@tool` + `create_sdk_mcp_server`, named `mcp__<server>__<tool>`.
- Limits: `max_turns`, `max_budget_usd` (a client-side estimate that can overshoot; subagent spend counts toward it).
- Also: `cwd`, `output_format` (JSON schema structured output), and `agents` (SDK subagents).
- Terms: SDK use is governed by Anthropic's Commercial Terms of Service, while the Python repo's LICENSE file is MIT. How the two interact is an unresolved legal question; record it, don't resolve it.

## Shared Vocabulary (the interface every document must use verbatim)

**Hierarchy** (owner clarification, 2026-12-14). There are five core pillars. They are management and orchestration subsystems, not specialist agents:

| Pillar | Class | Answers | Package |
|---|---|---|---|
| Master Agent | `MasterAgent` | What happens next for this project? | `agentos.pillars.master_agent` |
| Session Manager | `SessionManager` | How does any LLM session run, stay within budget, checkpoint and recover? | `agentos.pillars.session_manager` |
| Feedback Agent | `FeedbackAgent` | Is this deliverable good enough? | `agentos.pillars.feedback_agent` |
| MultiAgent Manager | `MultiAgentManager` | Who does this task, with which configuration? | `agentos.pillars.multi_agent_manager` |
| Repo Manager | `RepoManager` | Where is the code, and how do changes get isolated and integrated? | `agentos.pillars.repo_manager` |

- Specialist agents (Frontend Developer, Backend Developer, QA Engineer, DevOps Engineer, AI Engineer, …) are **workers**. They are data (`agent_versions`, built from agent packages), not code. The MultiAgent Manager turns one into a `WorkerSpec`, and the Session Manager runs it.
- The brief's "MultiAgentsManager" is named `MultiAgentManager`, per the owner's latest wording.
- **Supporting services** (not pillars):
  - `agentos.services.experience`: `ExperienceManager` + private memory.
  - `agentos.services.packages`.
  - `agentos.services.policy`: permissions, approvals, budget policy.
- **Infrastructure:**
  - `agentos.infrastructure.runtime`: the `AgentRuntime` protocol. `runtime/claude/ClaudeRuntime` is the ONLY importer of `claude_agent_sdk`.
  - `agentos.infrastructure.events`: `EventBus`, persisted to `events`, with WS fan-out.
  - `agentos.infrastructure.storage.postgres`.
- **Edges:** `agentos.api` and `agentos.core` (settings, ids, errors, clock; it imports nothing).

**Communication rules:**
1. Commands flow **down** only from the Master Agent to the other four pillars.
2. Pillars report **up** by publishing events; they never call the Master Agent.
3. Pillars may make **read-only queries** to each other through published interfaces.
4. Every LLM session, including the Master Agent's and Feedback Agent's own reasoning, runs through the Session Manager.

**State ownership** (only the owner writes; others read through the owner's interface):

| Owner | Tables |
|---|---|
| Master Agent | `projects`, `discovery_questions`, `project_plans`, `milestones`, `tasks`, `task_dependencies` |
| Session Manager | `sessions`, `checkpoints`, `execution_environments` |
| Feedback Agent | `evaluations`, `human_feedback` |
| MultiAgent Manager | `agents`, `agent_versions`, `agent_skills`, `agent_instances` |
| Repo Manager | `repositories`, `workspaces` |
| policy service | `approvals`, `permission_policies`, `execution_grants` |
| experience service | `experience_records`, `memory_entries`, `improvement_proposals` |
| packages service | `package_installations`, `package_exports`, `hub_package_cache` |
| events infrastructure | `events` (every component publishes through `EventBus`) |
| core | `user_settings` |

**Pillar interfaces** (documented as Python `Protocol` signatures in `docs/CORE_PILLARS.md`, implemented in Phase 2):
- `MasterAgent`:
  - `start_project(req: ProjectRequest) -> ProjectId`
  - `submit_answers(project_id, answers: list[DiscoveryAnswer]) -> None`
  - `decide_plan(project_id, plan_id, decision: PlanDecision) -> None`
  - `pause(project_id)`, `resume(project_id)`, `cancel(project_id)`
  - `tick(project_id) -> TickResult`
- `SessionManager`:
  - `start(spec: SessionSpec) -> SessionHandle`
  - `wait(session_id) -> SessionResult`
  - `interrupt(session_id)`
  - `checkpoint(session_id, reason: CheckpointReason) -> CheckpointId`
  - `recover_interrupted() -> list[RecoveryOutcome]`
- `FeedbackAgent`:
  - `evaluate(req: EvaluationRequest) -> EvaluationResult`
  - `record_human_feedback(fb: HumanFeedbackInput) -> None`
- `MultiAgentManager`:
  - `propose_roster(plan: PlanDraft) -> RosterProposal`
  - `recruit(project_id, roster: ApprovedRoster) -> list[AgentInstanceRef]`
  - `assign(task_id) -> Assignment | None`
  - `worker_spec(instance_id, task_id) -> WorkerSpec`
  - `release(instance_id)`, `retire(instance_id)`
- `RepoManager`:
  - `inspect(repo_path) -> RepoInspection`
  - `prepare(project_id, repo_path) -> RepositoryRef`
  - `create_workspace(task_id) -> Workspace`
  - `diff(workspace_id) -> DiffSummary`
  - `overlapping_changes(workspace_ids) -> list[FileOverlap]`
  - `integrate(workspace_id) -> IntegrationResult`
  - `remove_workspace(workspace_id)`
  - `reconcile() -> ReconcileReport`

**Event names** use `<pillar>.<noun>.<verb-past>`, for example:
- `master.plan.proposed`, `master.task.state_changed`
- `session.started`, `session.checkpointed`, `session.completed`, `session.failed`, `session.budget_exhausted`, `session.interrupted`, `session.recovered`
- `feedback.evaluation.completed`
- `workforce.agent.recruited`, `workforce.agent.assigned`, `workforce.agent.released`
- `repo.workspace.created`, `repo.workspace.integrated`, `repo.workspace.conflicted`
- `policy.approval.requested`, `policy.approval.resolved`

**Module layout** (`backend/agentos/`):
- `api/`, `core/`
- `pillars/{master_agent,session_manager,feedback_agent,multi_agent_manager,repo_manager}/`
- `services/{experience,packages,policy}/`
- `infrastructure/{runtime/claude,events,storage/postgres}/`

The deviations from the brief are recorded in `SYSTEM_ARCHITECTURE.md`:
- The extra `backend/agentos/` level makes the import name `agentos`.
- The pillar-first layout replaces `orchestrator/`, `managers/`, `agents/` and `tasks/`. The state machine and task graph live in `master_agent`; evaluation checks live in `feedback_agent`.
- `policy` is added.
- `memory/` is folded into `services/experience`.
- `docs/architecture/` is not created; docs stay at `docs/` root per the brief's list.
- Modules are created in Phase 2 with their first code, not as empty folders.

**Planes (owner clarification B):**
- **Control plane:** a single host process containing:
  - the 5 pillars;
  - the services;
  - `agentos.infrastructure.sandbox` (`DockerSandbox`, the ONLY user of the Docker Engine API);
  - `agentos.infrastructure.gateway` (`AgentGateway`).
- **`AgentGateway`:** a separate listener on `127.0.0.1:${AGENTOS_GATEWAY_PORT:-58787}`. It serves three routes, and every request needs the per-session bearer token:
  - `/model/v1/messages` (+ `/count_tokens`): injects the real credential, meters cost, enforces the hard budget, and streams without buffering.
  - `/agent-api/v1/*`: progress, artifacts, memory queries, approval requests. Checked against the session's grant.
  - An HTTPS CONNECT egress proxy with a per-grant domain allowlist (default empty).
- **Execution plane:** one ephemeral container per session, from image `agentos/agent-runner:<agentos-version>` (Python 3.13 + `claude-agent-sdk` + git-less toolchain).
  - Entrypoint `agentos-runner`: reads `/agentos/session.json` (ro), streams SDK messages as JSON lines on stdout.
  - Network: `agentos-exec` (`internal: true`), which reaches only the `agentos-relay` container (`alpine/socat`, also on the default network). The relay forwards to `host.docker.internal:$AGENTOS_GATEWAY_PORT`.
  - Container defaults:
    - `--read-only`, `--cap-drop ALL`, `--security-opt no-new-privileges`;
    - non-root user;
    - `--pids-limit 256`, `--memory 1g`, `--cpus 1`, tmpfs `/tmp`;
    - wall-clock timeout (default 30 min);
    - no Docker socket, no host home.
  - Mounts:
    - `/workspace`: worktree ro, plus the grant's `write_paths` rw on top;
    - `/workspace/.git` masked;
    - `/agentos/claude`: per-session `CLAUDE_CONFIG_DIR`, rw;
    - `/agentos/session.json`: ro.
  - SDK options in the container: `setting_sources=[]`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, `cwd=/workspace`, `max_turns`, `max_budget_usd`, plus `env` with `ANTHROPIC_BASE_URL=http://agentos-relay:8787/model` and `ANTHROPIC_AUTH_TOKEN=<session token>`.
- **Pillar and service sessions:**
  - Master Agent and MultiAgent Manager LLM calls run on the host with no built-in tools (`tools=[]`), only in-process read-only MCP tools, still through the gateway.
  - Feedback Agent check runs and review sessions run in containers with the workspace read-only.
  - Repo Manager runs host git with `-c core.hooksPath=/dev/null -c core.fsmonitor=false` and never executes project code.
- **`ExecutionGrant`:** one per session, owned by the policy service. Fields:
  - `read_paths`, `write_paths`;
  - `tools_allowed`, `tools_denied`;
  - `egress_domains`;
  - `cpu`, `memory_mb`, `pids`, `timeout_s`;
  - `budget_usd`, `max_turns`;
  - `approval_required` (list of operation kinds);
  - `token_sha256`, `expires_at`.

  The effective grant is the intersection of four permission sets: the package's `permissions.yaml`, the role policy, the project policy and the task grant. It is revoked at session end. Revocation invalidates the token, removes the container and drops the mounts.

**State machines:**
- `ProjectStatus`: `draft → discovery → planning → awaiting_plan_approval → executing ⇄ paused → reviewing → completed`. `cancelled` and `failed` are reachable from any non-terminal state.
- `TaskStatus`: `pending → ready → running → in_review → awaiting_approval → done`.
  - `in_review → needs_changes → ready`, at most `max_review_cycles` times (default 3).
  - `blocked` (a dependency failed, a merge conflict, the budget is exhausted, or a human must answer) → `ready`.
  - `failed` and `cancelled` are terminal.
- `AgentInstanceStatus`: `provisioning → idle ⇄ working → suspended → retired`.
- `SessionStatus`: `active → completed | interrupted → recovered | abandoned`.
- `ApprovalStatus`: `pending → approved | rejected | expired`.

**Tables** (PostgreSQL schema `public`; privacy class P = private, never exported; S = shareable only through a reviewed export; M = sync metadata):

| Group | Tables (privacy) |
|---|---|
| Projects | `projects` (P), `discovery_questions` (P), `project_plans` (P, versioned), `milestones` (P), `tasks` (P), `task_dependencies` (P) |
| Workforce | `agents` (S), `agent_versions` (S, immutable, `content_sha256`), `agent_skills` (S), `agent_instances` (P) |
| Repository | `repositories` (P), `workspaces` (P, with `write_paths`) |
| Execution | `sessions` (P, `role` = master/feedback/worker), `checkpoints` (P), `execution_environments` (P), `events` (P, append-only, `BIGSERIAL id`) |
| Policy | `approvals` (P), `permission_policies` (P), `execution_grants` (P, stores token hash only) |
| Evaluation | `evaluations` (P), `human_feedback` (P) |
| Experience | `experience_records` (P), `memory_entries` (P, `tsvector` full-text), `improvement_proposals` (P until accepted, then the change becomes a new `agent_versions` row) |
| Packages | `package_installations` (M), `package_exports` (M), `hub_package_cache` (M) |
| Settings | `user_settings` (P, never secrets) |

Primary keys are UUIDv7 (`uuid` type, generated in the application), except `events.id` (`BIGSERIAL`, the ordering key). All timestamps are `timestamptz`.

**Paths and environment:**
- `AGENTOS_HOME` (default `~/.agentos`) holds `workspaces/<project_id>/<task_id>/` (git worktrees) and `claude/` (used as `CLAUDE_CONFIG_DIR` for agent sessions).
- Git branches: `agentos/<project-slug>/integration` and `agentos/<project-slug>/task-<short-id>`.
- Database: `AGENTOS_DATABASE_URL` overrides the default URL, which is assembled from `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `AGENTOS_DB_HOST` (default `127.0.0.1`) and `AGENTOS_DB_PORT` (default `55432`). The driver is `postgresql+psycopg`.

**Agent package:**
- Layout: `manifest.yaml`, `agent.yaml`, `permissions.yaml`, `instructions/`, `skills/<skill>/SKILL.md`, `workflows/*.yaml`, `evaluations/<bench>/`, `CHANGELOG.md`, `LICENSE`, `CHECKSUMS`.
- `CHECKSUMS` is in `shasum -a 256` format and covers every file except itself.
- The package digest is the SHA-256 of `CHECKSUMS`.
- Manifest `apiVersion: agentos/package/v1alpha1`, `kind: AgentPackage`. Package id `<namespace>/<name>`, version SemVer 2.0.0.
- Verification status is Hub-assigned metadata, never self-declared inside a package.
- Archive: `<name>-<version>.agentpkg.tar.gz`.

**Hub contract (future):** base `/api/v1`, endpoints:
- `GET /packages`
- `GET /packages/{namespace}/{name}`
- `GET /packages/{namespace}/{name}/versions`
- `GET /packages/{namespace}/{name}/versions/{version}`
- `GET …/versions/{version}/archive`
- `GET …/versions/{version}/evaluations`
- `POST /packages/{namespace}/{name}/versions` (publish, token auth)
- `POST …/versions/{version}/yank`

Pulls are anonymous. The publish token lives in the OS keychain.

## Review Focus

1. **The repo path contains a space ("AI System").** Every script works from it. Pinned by `verify-foundation.sh`, which runs from the real path (Task 1).
2. **`POSTGRES_PASSWORD` is missing or empty.** Compose refuses to render; it never starts a database without a password. Test in Task 1.
3. **Restore against a database that has data.** `db-restore.sh` refuses without `--yes` and leaves the data untouched. Test in Task 1.
4. **Secrets or backups slip into git.** `.env`, `backups/x.dump` and `foo.dump` are git-ignored. Test in Task 1.
5. **Port 55432 is taken, or the user changes the port.** `AGENTOS_DB_PORT` moves the published port, and the database still binds only to `127.0.0.1`. Test in Task 1, which uses a non-default port.

---

### Task 1: PostgreSQL runtime, secrets bootstrap, backup and restore

**Files:**
- Create: `.gitignore`, `.env.example`, `docker-compose.yml`
- Create: `scripts/init-env.sh`, `scripts/db-backup.sh`, `scripts/db-restore.sh`
- Test: `scripts/verify-foundation.sh`

**Interfaces:**
- Produces:
  - `scripts/verify-foundation.sh` (exit 0 = all Phase 1 checks pass; later tasks append check functions).
  - `scripts/db-backup.sh [output_dir]`, which prints the path of the dump it wrote.
  - `scripts/db-restore.sh --yes <dump_file>`.
  - Compose service name `postgres`, volume key `pgdata`, project name `agentos`.

- [ ] **Step 1: Write the failing test `scripts/verify-foundation.sh`** (bash, `set -euo pipefail`, `cd` to the repo root via `"$(dirname "$0")/.."`). It runs an isolated stack: `COMPOSE_PROJECT_NAME=agentos-verify`, `COMPOSE_ENV_FILES=<tmp env with random password, AGENTOS_DB_PORT=55439>`, and a `trap` that runs `docker compose down -v`. Checks, each printing `PASS <name>` or failing:
  - `compose_config_valid`: `docker compose config -q` succeeds.
  - `password_required`: with an env file lacking `POSTGRES_PASSWORD`, `docker compose config` exits non-zero.
  - `loopback_only`: after `up -d --wait`, `docker compose port postgres 5432` prints exactly `127.0.0.1:55439`.
  - `persists_across_restart`: create table `verify_probe(v text)` and insert `'alpha'`; run `down` (no `-v`) then `up -d --wait`; the row is still there.
  - `backup_restore_roundtrip`: `db-backup.sh "$tmp"` → insert `'beta'` → `db-restore.sh --yes <dump>` → rows are exactly `alpha`.
  - `restore_requires_yes`: `db-restore.sh <dump>` exits non-zero and the row count is unchanged.
  - `secrets_ignored`: `git check-ignore -q .env backups/x.dump foo.dump`.
- [ ] **Step 2: Run it to verify it fails.** Run `bash scripts/verify-foundation.sh`. Expected: FAIL at `compose_config_valid` (no `docker-compose.yml`).
- [ ] **Step 3: Implement `docker-compose.yml`:**
  - top-level `name: agentos`; image `postgres:18-alpine`;
  - `POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD in .env (run scripts/init-env.sh)}`;
  - `POSTGRES_USER` and `POSTGRES_DB` default to `agentos`;
  - port `"127.0.0.1:${AGENTOS_DB_PORT:-55432}:5432"`; volume `pgdata:/var/lib/postgresql`;
  - healthcheck `pg_isready -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"`; `restart: unless-stopped`.
- [ ] **Step 4: Implement `.env.example`.** It holds every variable from Shared Vocabulary "Paths and environment" plus `ANTHROPIC_API_KEY=` (empty, with a comment that Phase 2 reads it, and naming the alternative providers' variables). `POSTGRES_PASSWORD` is empty.
- [ ] **Step 5: Implement `scripts/init-env.sh`.** It copies `.env.example` to `.env` only if `.env` is absent, fills `POSTGRES_PASSWORD` with `openssl rand -hex 24`, sets mode `600` on `.env`, and never prints the password.
- [ ] **Step 6: Implement `scripts/db-backup.sh` and `scripts/db-restore.sh`.**
  - Backup: `docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc'` into `${1:-backups}/agentos-<UTC yyyymmddTHHMMSSZ>.dump`, with mode `600`.
  - Restore: requires `--yes` and an existing file, then pipes it to `pg_restore --clean --if-exists --no-owner --single-transaction`.
  - Both use the container's env, not the host's.
- [ ] **Step 7: Implement `.gitignore`.** It covers `.env`, `.env.*` except `!.env.example`, `backups/`, `*.dump`, the Python and Node build/cache dirs, `.venv/`, `node_modules/`, `dist/`, `.DS_Store`, `playwright-report/`, `test-results/`.
- [ ] **Step 8: Run the test.** Run `bash scripts/verify-foundation.sh`. Expected: seven `PASS` lines, exit 0, and no `agentos-verify` volume left (`docker volume ls -q | grep -c agentos-verify` → `0`).
- [ ] **Step 9: Commit** (if approved): `git add .gitignore .env.example docker-compose.yml scripts/ && git commit -m "feat: local PostgreSQL runtime with backup and restore"`

### Task 2: Repository skeleton and documentation link check

**Files:**
- Create: `LICENSE` (Apache-2.0 full text from https://www.apache.org/licenses/LICENSE-2.0.txt)
- Create: `README.md`, `apps/web/README.md`, `backend/README.md`, `database/migrations/README.md`, `agent_templates/README.md`, `tests/README.md`
- Create: `docs/README.md` (the documentation index), `docs/development/LOCAL_SETUP.md`, `scripts/check_doc_links.py`
- Modify: `scripts/verify-foundation.sh` (add checks)

**Interfaces:**
- Produces: `python3 scripts/check_doc_links.py [root]`. It exits 1 and prints `file:line -> target` for every relative Markdown link (excluding `http(s):`, `mailto:` and pure `#anchor` links) whose target path does not exist. It uses the standard library only.

- [ ] **Step 1: Add failing checks to `verify-foundation.sh`:**
  - `link_checker_detects_broken`: make a temp dir with `a.md` containing `[x](missing.md)`; the checker on that dir exits 1 and its output contains `missing.md`.
  - `doc_links_resolve`: `python3 scripts/check_doc_links.py .` exits 0.
  - `skeleton_present`: every file listed for this task exists.
- [ ] **Step 2: Run it to verify it fails.** Run `bash scripts/verify-foundation.sh`. Expected: FAIL at `link_checker_detects_broken`.
- [ ] **Step 3: Implement `scripts/check_doc_links.py`.** Use a regex for `\[[^\]]*\]\(([^)\s]+)\)`, strip `#fragment`, and resolve relative to the linking file.
- [ ] **Step 4: Write the READMEs.**
  - Folder READMEs are at most 10 lines: the folder's purpose, the phase in which it gets code, and a link to the governing doc. `backend/README.md` links to the module table in `SYSTEM_ARCHITECTURE.md` instead of repeating it.
  - Root `README.md`: the one-paragraph product summary; the status line "Phase 1: architecture and foundation. No runnable application yet."; prerequisites; the DB quickstart (`scripts/init-env.sh`, `docker compose up -d --wait`, backup, restore); the data notice that Claude inference sends prompts and context to Anthropic or the chosen provider; the docs index link; the license.
  - `LOCAL_SETUP.md`: the same commands with details, port override, and the note that changing `POSTGRES_PASSWORD` after the first start does not change the existing database's password (the image applies it only at initialisation), and how to rotate it.
- [ ] **Step 5: Run it.** Run `bash scripts/verify-foundation.sh`. Expected: all checks PASS. Links to docs that do not exist yet are not allowed: `docs/README.md` lists the planned docs as plain text until each task adds its link.
- [ ] **Step 6: Commit** (if approved).

### Task 3: Product requirements

**Files:** Create `docs/PRODUCT_REQUIREMENTS.md`; modify `docs/README.md` (add link).

**Must cover:**
- The vision.
- Two products with the "Hub is not an execution environment" rule.
- Personas: a local developer or solo builder; later, a package contributor.
- The user journeys:
  - describe → clarify → plan approval → workforce runs → approvals → review → experience;
  - pull a community agent;
  - publish an improved agent.
- Functional requirements numbered `FR-<area>-<n>`. The areas are PROJ, PLAN, WORK, EXEC, REPO, SESS, EVAL, EXP, PKG, HUB, UI, SEC.
- Non-functional requirements `NFR-<n>`: local-first, works without the Hub, recoverable after a crash, budgeted cost, no mandatory telemetry or cloud accounts, remote Postgres by configuration only.
- The seven navigation sections, each with the question it answers.
- The cost model: the user's own API key or provider, and pay per token.
- Out of scope for v1: model training, blockchain or tokens, multi-user local auth, hosted execution.

- [ ] **Step 1:** Write the document. Each FR is one testable sentence.
- [ ] **Step 2: Verify.** Run `bash scripts/verify-foundation.sh` (links PASS). Run `grep -c '^- \*\*FR-' docs/PRODUCT_REQUIREMENTS.md` → ≥ 30.
- [ ] **Step 3: Commit** (if approved).

### Task 4: System architecture and runtime ADRs

**Files:**
- Create: `docs/SYSTEM_ARCHITECTURE.md`, `docs/decisions/README.md` (index + ADR template)
- Create: `docs/decisions/0001-modular-monolith.md`, `0003-claude-agent-sdk-runtime.md`, `0004-deterministic-orchestration.md`, `0005-local-agent-execution.md`, `0009-five-core-pillars.md`, `0010-container-isolated-execution-plane.md`
- Create: `docs/CORE_PILLARS.md` (per pillar: purpose, responsibilities, non-responsibilities, interface, commands accepted, events emitted/consumed, state owned, privilege and isolation level, failure handling, independent test strategy)
- Create: `docs/ISOLATION_ARCHITECTURE.md` (planes diagram, permission boundaries, grant lifecycle, container lifecycle, gateway, threat assumptions, security limitations, verified probe results) and `scripts/probe-isolation.sh` (re-runs the 2026-12-14 network/read-only probe; cleans up after itself)

**Must cover (architecture):**
- A context diagram (Mermaid): user ↔ web UI ↔ API ↔ orchestrator ↔ runtime ↔ Claude provider; Postgres; git repos; Hub (future, dashed).
- The module table from Shared Vocabulary, plus the import rules: `runtime/claude` is the only SDK importer; `packages` never reads P tables; `core` imports nothing.
- The structure deviations, with reasons.
- The process model: one Python process, FastAPI + asyncio `WorkerPool` with default concurrency 2, configurable; no Redis or Celery.
- The request flow (REST commands) and live flow (the `EventBus` persists to `events`, then sends to the WS `/ws/projects/{id}` with a resume-from `last_event_id`).
- Local API security: bind `127.0.0.1`, `TrustedHostMiddleware`, a per-install random token required on REST mutations and WS, CORS restricted to the UI origin.
- Configuration via `pydantic-settings`.
- The frontend: Vite + React + Tailwind in `apps/web`; FastAPI serves the built assets in production.
- The verified versions table.
- The deployment variants: local Docker DB versus remote DB by URL.

**ADRs** use the format Status / Date / Context / Decision / Consequences / Alternatives:
- **0003:**
  - Use the Claude Agent SDK behind an `AgentRuntime` protocol.
  - Authenticate by API key or provider; claude.ai login is disallowed (quote the docs).
  - `CLAUDE_CONFIG_DIR=$AGENTOS_HOME/claude` isolates agents from the user's personal Claude settings.
  - Record the Commercial Terms vs MIT question as open.
- **0004:**
  - The state machine owns transitions; LLM agents return `output_format` JSON validated by Pydantic.
  - SDK subagents are rejected for the workforce (shared budget and permissions, final message only, no identity) but allowed inside a specialist.
- **0005:**
  - Execution is local; each task gets its own git worktree under `AGENTOS_HOME`.
  - An `ExecutionEnvironment` seam (`LocalWorktreeEnvironment` now, `DockerEnvironment` later) keeps Docker optional.

- [ ] **Step 1:** Write the 6 files.
- [ ] **Step 2: Verify.** Run `bash scripts/verify-foundation.sh` (PASS). `grep -l 'claude_agent_sdk' docs/SYSTEM_ARCHITECTURE.md` matches (the import rule is stated).
- [ ] **Step 3: Commit** (if approved).

### Task 5: Database schema and the PostgreSQL ADR

**Files:** Create `docs/DATABASE_SCHEMA.md` and `docs/decisions/0002-postgresql-in-docker.md`.

**Must cover:**
- Every table from Shared Vocabulary, each with:
  - columns (name, type, null, default);
  - PK / FK with `ON DELETE` behaviour;
  - indexes, with the query each serves;
  - privacy class.
- An ER diagram (Mermaid).
- Key constraints:
  - `task_dependencies` has no self-reference (CHECK); cycle prevention is enforced in `tasks` code.
  - `agent_versions` is unique on `(agent_id, version)` and immutable (no UPDATE path).
  - `events` is append-only.
  - Exactly one `project_plans` row per project may have status `approved` (a partial unique index).
- Transactions: one per state-machine transition, which writes the state change and its `events` row atomically.
- Connection handling: an async engine, pool sizing, `pool_pre_ping`, statement timeout.
- Migration policy: Alembic, `script_location = database/migrations`, the first revision written in Phase 2, no edits to applied revisions.
- Backup and restore (link to `LOCAL_SETUP.md`).
- Remote-DB readiness (`sslmode` via URL).
- An explicit note that Hub accounts and hosted packages are not in this database.

**ADR 0002 records:**
- PostgreSQL 18 over 19.0 (a .0 release).
- psycopg 3 as the one driver for sync (Alembic) and async (app).
- Full-text `tsvector` instead of pgvector for memory, until a later ADR.
- No SQLite.

- [ ] **Step 1:** Write both files.
- [ ] **Step 2: Verify.** Run `bash scripts/verify-foundation.sh` (PASS). Check that every table name from Shared Vocabulary appears as a `### \`<table>\`` heading: `for t in projects discovery_questions project_plans milestones tasks task_dependencies agents agent_versions agent_skills agent_instances repositories workspaces sessions checkpoints execution_environments approvals permission_policies execution_grants events evaluations human_feedback experience_records memory_entries improvement_proposals package_installations package_exports hub_package_cache user_settings; do grep -q "### \`$t\`" docs/DATABASE_SCHEMA.md || echo MISSING $t; done` → no output.
- [ ] **Step 3: Commit** (if approved).

### Task 6: Agent lifecycle

**Files:** Create `docs/AGENT_LIFECYCLE.md`.

**Must cover:**
- The identity chain: agent → agent version → agent instance → session.
- All state machines from Shared Vocabulary as Mermaid `stateDiagram-v2`, with the trigger and guard for every transition.
- The end-to-end flow:
  - discovery: `MasterAgent` emits `discovery_questions`;
  - planning: `MasterAgent` emits a plan JSON, which is validated (DAG, known roles, acceptance criteria per task);
  - the approval gate, which includes the roster and the budget;
  - recruitment by `MultiAgentsManager`;
  - scheduling by `TaskScheduler` (ready-set, concurrency);
  - workspace: `RepoManager` creates the worktree and branch;
  - execution: `SessionManager` + `ClaudeRuntime` with `cwd` = worktree, `max_turns`, `max_budget_usd`;
  - review: `FeedbackAgent` + `evaluation` checks → verdict;
  - integration: a merge into the integration branch, after approval or per a policy setting;
  - experience: `ExperienceManager`.
- Session continuity:
  - The master is invoked in short sessions seeded with a state brief compiled from the DB, never one endless session.
  - Checkpoints are taken at the `PreCompact` hook, at task completion, and on budget events.
  - Recovery on startup: `active` sessions become `interrupted`; the SDK `resume` is tried if a transcript exists, otherwise a new session starts from the last checkpoint.
- Manager responsibilities and an "avoid" list: no manager per role, no agent-to-agent free chat; agents communicate only through tasks, artifacts and the master.
- Budget exhaustion makes a task `blocked`, with an approval request.

- [ ] **Step 1:** Write the document.
- [ ] **Step 2: Verify.** Run `bash scripts/verify-foundation.sh` (PASS). `grep -c 'stateDiagram-v2' docs/AGENT_LIFECYCLE.md` → ≥ 4.
- [ ] **Step 3: Commit** (if approved).

### Task 7: Agent experience and the separation ADR

**Files:** Create `docs/AGENT_EXPERIENCE.md` and `docs/decisions/0006-private-and-community-experience-separation.md`.

**Must cover:**
- The private versus community definitions (the brief's lists).
- A table mapping each data kind to a privacy class and storage.
- The pipeline:
  1. A task outcome and its evaluation become an `experience_records` row.
  2. `ExperienceManager` distils repeated evidence into an `improvement_proposals` row (diff against an `agent_versions` row, with evidence links).
  3. The user reviews it.
  4. Acceptance creates a new local `agent_versions` row.
  5. Optionally, export becomes a package candidate, which the user reviews again before publishing.
- The rule: nothing leaves the machine without two explicit user actions (accept, then publish).
- The export allowlist (agent definition fields only) and blocklist (memory, transcripts, project paths, secrets).
- Secret and path scanning on export.
- What "verified improvement" means: evaluation benchmarks re-run against the new version.
- No weight training, no blockchain.

- [ ] **Step 1:** Write both files.
- [ ] **Step 2: Verify.** Run `bash scripts/verify-foundation.sh` (PASS).
- [ ] **Step 3: Commit** (if approved).

### Task 8: Agent package specification, example package, package ADR

**Files:**
- Create: `docs/AGENT_PACKAGE_SPEC.md`, `docs/decisions/0007-agent-package-format.md`
- Create: `agent_templates/frontend-developer/` with every file from the Shared Vocabulary layout, including one skill, one workflow, one evaluation benchmark and `CHECKSUMS`
- Modify: `scripts/verify-foundation.sh`

**Must cover (spec):**
- The `manifest.yaml`, `agent.yaml` and `permissions.yaml` schemas, as field tables (name, type, required, rules), covering every item in the brief's package list.
- The `skills/<name>/SKILL.md` format, using the same frontmatter (`name`, `description`) as Claude Agent Skills, for portability.
- The workflow and evaluation formats.
- Integrity via `CHECKSUMS` and the digest.
- Forbidden content.
- Compatibility (`compatibility.agentos` SemVer range, `compatibility.runtime: claude-agent-sdk`).
- Versioning and changelog rules.
- Install validation steps:
  1. Size limits.
  2. Path traversal and symlink rejection.
  3. Checksum verification.
  4. Schema validation.
  5. A permission diff shown to the user.
  6. Install into `package_installations`, plus a new `agent_versions` row.
- Rollback: the previous `agent_versions` row stays and is re-selectable.
- Independence from the DB schema.

- [ ] **Step 1: Add a failing check to `verify-foundation.sh`.**
  - `example_package_checksums`: `(cd agent_templates/frontend-developer && shasum -a 256 -c CHECKSUMS)` succeeds.
  - `example_package_yaml_parses`: `docker run --rm -v "$PWD/agent_templates":/p:ro python:3.13-alpine sh -c 'pip -q install pyyaml==6.0.4 && python -c "…yaml.safe_load each *.yaml…"'` exits 0.
- [ ] **Step 2:** Run it. Expected: FAIL (no package).
- [ ] **Step 3:** Write the spec, the ADR, and the example package files. Generate `CHECKSUMS` last with `find . -type f ! -name CHECKSUMS | sort | xargs shasum -a 256 > CHECKSUMS`.
- [ ] **Step 4:** Run `bash scripts/verify-foundation.sh`. Expected: all PASS.
- [ ] **Step 5: Commit** (if approved).

### Task 9: Community Hub architecture and the distribution ADR

**Files:** Create `docs/COMMUNITY_HUB_ARCHITECTURE.md` and `docs/decisions/0008-community-distribution-via-hub.md`.

**Must cover:**
- Hub responsibilities from the brief.
- The explicit non-responsibilities: no execution, and it never receives private data.
- Its own separate stack and repository; its own database for accounts, packages and evaluations; object storage for archives.
- The REST contract from Shared Vocabulary, with request and response JSON examples, error format, pagination, and an `ETag` / `If-None-Match` sync.
- Namespaces and ownership.
- Publish flow: the token; the Hub re-computes the digest, scans, and runs benchmarks asynchronously, which drives the verification states `unverified → checks_passed | checks_failed`, plus a later `reviewed`.
- Yank (versions are never deleted).
- The local side: the `packages` module, `hub_package_cache`, and pull/install/update/rollback mapped to Phase 4.
- Offline behaviour: AgentOS is fully functional with no Hub.
- Open decisions: package signing scheme, Hub hosting, and naming.

- [ ] **Step 1:** Write both files.
- [ ] **Step 2:** Run `bash scripts/verify-foundation.sh` (PASS).
- [ ] **Step 3: Commit** (if approved).

### Task 10: Security and privacy

**Files:** Create `docs/SECURITY.md`.

**Must cover:**
- A threat model table: asset, threat, control, phase. It covers:
  - the API key;
  - user repos;
  - private memory;
  - a malicious community package;
  - prompt injection from repository content;
  - a destructive tool call;
  - a local web UI CSRF or DNS-rebinding attack;
  - backups;
  - leakage in exports.
- Credential handling: secrets come only from the environment or `.env` (mode 600) in Phase 2, with the OS keychain later; never in the DB, packages, logs or events; redaction in event payloads.
- The permission model: deny by default; `permissions.yaml` declarations intersected with user policy; enforcement in `PreToolUse` + `can_use_tool` (allow rules pre-empt `can_use_tool`, so gated tools must not be in `allowed_tools`).
- Destructive-operation list requiring approval: `rm -rf` outside the worktree, git push / force / reset of non-AgentOS branches, merges into user branches, package installs, and network-capable tools when not declared.
- Controlled git: agents never touch the user's checked-out branch.
- Data-flow disclosure: prompts and context go to Anthropic or the chosen provider; nothing else leaves the machine without explicit action; no telemetry.
- Branding and terms compliance notes.
- An open-items list.

- [ ] **Step 1:** Write the document.
- [ ] **Step 2:** Run `bash scripts/verify-foundation.sh` (PASS).
- [ ] **Step 3: Commit** (if approved).

### Task 11: Roadmap, implementation status, Phase 2 handoff

**Files:** Create `docs/DEVELOPMENT_ROADMAP.md`, `docs/IMPLEMENTATION_STATUS.md` and `docs/NEXT_PHASE_HANDOFF.md`; modify `README.md` and `docs/README.md` (final links).

**Must cover:**
- **Roadmap:** Phases 1–4 from the brief. Phase 2 is broken into milestones M2.1–M2.n, each a thin vertical slice with its acceptance test. The order:
  1. Python project + settings + DB + first migration + `/health`.
  2. Runtime spike (one SDK call with budget and structured output).
  3. Project + discovery.
  4. Plan + approval.
  5. Agent registry + builtin templates.
  6. Worktrees + one specialist task end to end.
  7. Feedback evaluation.
  8. Live UI shell.
  9. Recovery.
  10. Private experience.
- **Status:** the real files created; the commands; the `verify-foundation.sh` output pasted from the final run; the decisions with ADR links; known issues (the Python 3.15 machine vs the 3.13 target, uv not installed, name collision, Terms vs MIT, the SDK `setting_sources` and Skills-loading behaviour not yet verified); the next milestone, M2.1.
- **Handoff:**
  - "Read first" list.
  - The exact first commands: install uv (needs owner approval), `uv python install 3.13`, create the root `pyproject.toml` with the versions table, `alembic init` pointed at `database/migrations`.
  - M2.1 acceptance criteria.
  - Decisions not to reopen.
  - Questions for the owner.

- [ ] **Step 1:** Run `bash scripts/verify-foundation.sh` and save the output.
- [ ] **Step 2:** Write the three documents, pasting the real output into the status document.
- [ ] **Step 3: Final verification.** Run `bash scripts/verify-foundation.sh` → all PASS. Run `ls docs/*.md | wc -l` → 14 (11 required + `README.md`, `CORE_PILLARS.md`, `ISOLATION_ARCHITECTURE.md`). Run `ls docs/decisions/0*.md | wc -l` → 10. Run `git status --short` → no `.env` or dump files listed.
- [ ] **Step 4: Commit** (if approved).

---

## Addendum C — Resource & Device Manager (owner clarification C, 2026-12-14)

The Shared Vocabulary above is extended as follows. Where this addendum and earlier text differ, this addendum wins.

**Renames:**
- `agentos.infrastructure.sandbox` / `DockerSandbox` → `agentos.infrastructure.isolation` / `IsolationManager`. It remains the only user of the Docker Engine API.

**New shared infrastructure service** (not a pillar): `agentos.infrastructure.resources` / `ResourceDeviceManager`.
- `inventory() -> DeviceInventory`: host CPU, RAM, GPU, disk; Docker VM CPUs and memory; container runtime features.
- `snapshot() -> CapacitySnapshot`: utilisation, pressure level, running containers' usage, active and queued counts.
- `request_admission(req: ResourceRequest) -> AdmissionDecision`: `launch | queue | reduce | reject`, with a reason and a `ResourceAllocation` when the decision is `launch`.
- `activate(allocation_id, environment_id)`, `release(allocation_id)`.
- `set_limits(policy: ResourcePolicy)`.
- Pressure responses: lower the dynamic concurrency; ask the Session Manager to checkpoint and then suspend.

**Coordination:**
- `MultiAgentManager.assign()` calls `request_admission`.
- The Isolation Manager applies allocation limits as `docker run` flags.
- Resource events go to the Master Agent.

**New tables** (owner: Resource & Device Manager): `device_inventory`, `resource_snapshots` (retention 7 days), `resource_allocations` (status `queued | reserved | active | released | rejected`), `resource_policies`.

**New table** (owner: policy service): `access_audit_log`, append-only. It records every grant issued, use denied, approval decided, revocation and expiry.

**Permission kinds** (in `permission_policies` and `execution_grants`):
- `fs.read`, `fs.write`, `fs.execute`, `fs.delete` (path-scoped)
- `shell.exec`
- `network.egress` (domain-scoped)
- `device.camera`, `device.microphone`, `device.usb`, `device.gpu`
- `docker.ops`
- `host.command`
- `secret.use` (named secret, injected by the gateway only)

Each kind is denied by default. Every rule has a scope (`global | project | agent | role | task`) and an optional `expires_at`.

**Events:**
- `resources.admission.decided`, `resources.pressure.changed`, `resources.capacity.low`
- `policy.permission.granted`, `policy.permission.denied`, `policy.permission.revoked`, `policy.permission.expired`

**Navigation:** add an 8th section, "Resources" (the Device & Resources dashboard).

**Task changes:**
- Task 4 also creates:
  - `docs/RESOURCE_AND_DEVICE_MANAGEMENT.md`: inventory sources per platform, the permission model, the admission algorithm, adaptive management, failure handling, the dashboard, and platform limitations including the measured host-vs-VM table;
  - `docs/decisions/0011-resource-and-device-manager.md`.
- Task 5 adds the five tables above.
- Task 11 expects 15 docs at `docs/*.md` and 11 ADRs.
