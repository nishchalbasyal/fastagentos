# AgentOS Phase 1 — Design (short)

Date: 2026-12-14
Status: Approved by the project owner on 2026-12-14
Scope: Phase 1 only (architecture and development foundation)

## Intent

AgentOS is a long-lived open-source product: a local, single-user AI workforce in which a Master
Agent plans work, recruits specialist agents and coordinates them on real repositories. A separate
product, AgentOS Hub, will later distribute reusable agent packages. Phase 1 produces the written
architecture and a minimal repository foundation. It implements no application features. Every
status statement must be true.

## Goals

- 11 documents under `docs/` (product requirements to next-phase handoff), as listed in the Phase 1 brief.
- 8 Architecture Decision Records under `docs/decisions/`.
- Monorepo skeleton, following the brief's structure, adjusted only where documented.
- Minimal, verified configuration: Docker Compose for PostgreSQL, `.env.example`, backup and restore
  scripts, `.gitignore`, `README.md`, `LICENSE`.
- An example agent package that illustrates the package specification.

## Non-goals

- No application code: no FastAPI app, no SQLAlchemy models, no Alembic environment, no React app.
- No AgentOS Hub implementation.
- No dependency installation into the user's machine.

## Anti-goals (failure even if "done")

- Placeholder code or stub interfaces that pretend to work.
- Status documents that claim untested work as working.
- Decorative architecture: managers or agents with no distinct responsibility.

## Constraints

- Stack is fixed by the brief: React + TypeScript + Tailwind; Python + FastAPI; Claude Agent SDK;
  custom Python state machine; PostgreSQL via Docker Compose; SQLAlchemy + Alembic; REST + WebSockets;
  asyncio workers; Git worktrees; Pytest + Playwright.
- No SQLite as primary database, no Redis, no Kubernetes, no microservices.
- Claude Agent SDK authentication: Anthropic's docs state that third-party developers may not offer
  claude.ai login or rate limits without prior approval. AgentOS uses API key, Amazon Bedrock,
  Claude Platform on AWS, Google Vertex or Microsoft Foundry authentication. Users pay per token, so
  budgets are a core feature.
- Environment found on 2026-12-14: empty folder, Docker Desktop 29.9.3 (running), Compose v5.7.0,
  Python 3.15.2, Node 26.13.1, git 2.50.1; uv, pnpm and psql not installed.

## Approaches considered (orchestration)

1. **Deterministic Python state machine + one Agent SDK session per agent instance (chosen).** The
   state machine owns plans, the task graph, transitions, approvals and budgets. The Master Agent and
   each specialist are separate SDK sessions that return structured output. Durable, inspectable and
   recoverable from PostgreSQL.
2. **SDK-native subagents under one Master session.** Rejected for the workforce: subagents share the
   parent's budget and permissions, return only a final message, and have no persistent identity, so
   per-agent approval, evaluation and experience cannot be tracked. Specialists may still use SDK
   subagents internally for their own sub-steps.
3. **LLM-driven orchestration (the Master Agent decides every transition).** Rejected: not
   reproducible, hard to recover after a crash, and the brief requires a custom state machine.

## Decisions

- Repository root is the working folder (`AI System/`); no extra `agentos/` nesting.
- `git init` done; nothing is committed unless the owner asks.
- PostgreSQL bound to `127.0.0.1` only, with a named volume and settings from `.env`.
- The schema is designed in `docs/DATABASE_SCHEMA.md`; the first Alembic migration is written in Phase 2.
- `pyproject.toml` and `apps/web/package.json` are created in Phase 2, with the code that uses them.
  Phase 1 records the verified dependency versions in the docs.
- Target Python 3.12–3.13 for the backend (driver wheels may lag Python 3.15). This is a Phase 2 item.
- Owner-overridable calls: "AgentOS" stays the working name until the first public release (name
  collision noted: at least five open-source agent projects use it). License: Apache-2.0.

## Verification in Phase 1

- `docker compose config` validates the Compose file.
- `docker compose up -d` brings PostgreSQL up healthy, only on `127.0.0.1`.
- Backup then restore round-trips a test row.
- The example package's YAML files parse.
- Every relative link in `docs/` resolves.

## Owner clarifications (2026-12-14, same day; they supplement and do not replace the above)

### A. Five core pillars

Master Agent, Session Manager, Feedback Agent, MultiAgent Manager and Repo Manager are the core
management and orchestration subsystems. Specialist agents are workers managed through them.

Each pillar documents:
- its responsibilities;
- its interface;
- the events it emits and consumes;
- the state it owns;
- its failure handling;
- how it is tested in isolation.

The architecture, schema, communication flows and roadmap reflect this hierarchy. Deliverables
added: `docs/CORE_PILLARS.md` and ADR 0009.

### B. Isolated agent execution

The system has two planes:
- **Control plane:** the five pillars, plus supporting services and infrastructure, in one host process.
- **Execution plane:** one ephemeral Docker container per specialist session (and per Feedback check
  run).

Git worktrees isolate repository changes. They are not a security boundary.

**Least privilege.** An `ExecutionGrant` is issued per session and is configurable by project, role
and task.

**Credentials.** These never enter a container. A host-side Agent Gateway does three things:
- injects the model credential (`ANTHROPIC_BASE_URL` plus a per-session `ANTHROPIC_AUTH_TOKEN`);
- mediates all backend and database access;
- enforces the egress allowlist.

**Network.** Containers sit on an `internal` Docker network that reaches only a relay to the
gateway. There is no Docker socket and no host home mount.

Verified on this machine (2026-12-14): an internal network blocks the internet, the host and
Postgres. A relay container reaches a host service bound to 127.0.0.1. `--read-only` works.

**Basis.** Anthropic's Agent SDK secure-deployment guidance recommends the same pattern: a
credential-injecting proxy outside the boundary, `--cap-drop ALL`, `--read-only`, no network except
through a proxy, `setting_sources=[]`, a per-tenant `CLAUDE_CONFIG_DIR`, and `max_turns`.

Deliverables added: `docs/ISOLATION_ARCHITECTURE.md` and ADR 0010. This supersedes the earlier plan
to make Docker optional for agent execution. The original brief's constraint still holds: Docker is
not needed for control-plane operations beyond PostgreSQL.

### C. Host device permissions and resource management

The Resource & Device Manager is a shared infrastructure service, not a sixth pillar. It
coordinates with the five pillars and with the Isolation Manager. It owns four responsibilities:
- device discovery;
- device and resource permission enforcement, together with the policy service (which decides) and
  the Isolation Manager (which applies);
- capacity monitoring;
- admission scheduling (launch, queue, reduce concurrency or reject).

**Device permissions** cover: filesystem read/write/execute/delete, shell, network, camera,
microphone, USB, Docker operations, host OS commands, and credentials or environment variables.
All are denied by default and can be configured per agent, project and task. They expire and
can be revoked, they are audited, and they are technically enforced.

**Naming:** "Isolation Manager" is the name for the component that provisions and enforces
execution environments. Earlier drafts called it `DockerSandbox`.

**Verified on this machine (2026-12-14):**

| | Host | Docker Desktop VM |
|---|---|---|
| CPU | Apple M5, 10 cores (4 performance + 6 efficiency) | 10 CPUs |
| Memory | 24 GiB | 7.7 GiB |
| GPU | Apple M5, Metal 4 | none exposed to Linux containers |
| Disk free | 308 GiB on the home volume | — |

On macOS, containers are bounded by the VM's allocation, not the host's.

Deliverables added:
- `docs/RESOURCE_AND_DEVICE_MANAGEMENT.md`
- ADR 0011
- a "Resources" navigation section (Device & Resources dashboard)

## Left to the builder

The exact wording and depth of each document, the table and column details of the schema, index
choices, the package manifest field names and the Hub API paths, within the constraints above.
