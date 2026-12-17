# AgentOS — System Architecture

- **Status:** designed in Phase 1 (2026-12-14). **Implemented so far (M2.1, 2026-12-15):** the PostgreSQL container and its scripts, `agentos.core`, the async storage engine, the first migration, the `EventBus`, `agentos serve` with `/api/health`, and import-linter enforcement of three of the §4 dependency rules. Everything else is designed only. See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).
- **Scope:** the local AgentOS application. The Hub is covered in [COMMUNITY_HUB_ARCHITECTURE.md](COMMUNITY_HUB_ARCHITECTURE.md).

This is the map. Detail lives in the following documents. This file links to them instead of repeating them.

| Topic | Document |
|---|---|
| The five pillars (interfaces, events, state, failures, tests) | [CORE_PILLARS.md](CORE_PILLARS.md) |
| Control plane vs execution plane, containers, gateway, grants | [ISOLATION_ARCHITECTURE.md](ISOLATION_ARCHITECTURE.md) |
| Device permissions, capacity, admission scheduling | [RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md) |
| Tables, ownership, privacy classes | [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) |
| State machines and the end-to-end flow | [AGENT_LIFECYCLE.md](AGENT_LIFECYCLE.md) |
| Threat model | [SECURITY.md](SECURITY.md) |
| Why each decision was made | [decisions/](decisions/README.md) |

## 1. Architectural principles

1. **Modular monolith.** One backend process on the host, strict module boundaries, and no microservices ([ADR 0001](decisions/0001-modular-monolith.md)).
2. **Two planes.** The *control plane* (trusted, on the host) coordinates and authorises. The *execution plane* (untrusted, in containers) does the agent work ([ADR 0015](decisions/0015-provider-neutral-gateway-and-runner-images.md)).
3. **Five pillars.**
   - Master Agent, Session Manager, Feedback Agent, MultiAgent Manager and Repo Manager are the core subsystems ([ADR 0009](decisions/0009-five-core-pillars.md)).
   - Specialist agents are workers, defined as **data** (agent versions), not code.
4. **Deterministic orchestration.**
   - A state machine owns every transition.
   - Language models propose plans, reviews and work; code validates and decides what happens next ([ADR 0004](decisions/0004-deterministic-orchestration.md)).
5. **Deny by default.** Every agent permission comes from a per-session grant ([ISOLATION_ARCHITECTURE.md §6](ISOLATION_ARCHITECTURE.md#6-execution-grants)).
6. **Local and private.** Execution is local, and data stays in the user's PostgreSQL. Only model inference leaves the machine ([ADR 0005](decisions/0005-local-agent-execution.md)).
7. **Everything is an event.** Every state change persists an event, in the same transaction as the change. The UI, the audit log and recovery all read the same stream.

## 2. System context

```mermaid
flowchart LR
  user([User]) -->|browser, 127.0.0.1| ui[Web UI<br/>React + TS]
  ui <-->|REST + WebSocket| cp[AgentOS control plane<br/>one Python process on the host]
  cp <-->|SQL| db[(PostgreSQL 18<br/>Docker, 127.0.0.1)]
  cp <-->|git CLI| repo[(User's git repository<br/>+ AgentOS worktrees)]
  cp -->|Docker Engine API| docker[[Docker]]
  docker --> exec[Execution plane<br/>ephemeral agent containers]
  exec -->|only route: relay → Agent Gateway| cp
  cp -->|HTTPS, API key injected| llm[Model provider<br/>Anthropic / Bedrock / Vertex / Foundry]
  cp -.->|Phase 4, optional, HTTPS| hub[(AgentOS Hub)]
```

## 3. Component hierarchy

```mermaid
flowchart TB
  subgraph CP[Control plane: host process]
    direction TB
    subgraph PIL[Five core pillars]
      MA[Master Agent]
      SM[Session Manager]
      FA[Feedback Agent]
      MAM[MultiAgent Manager]
      RM[Repo Manager]
    end
    subgraph SVC[Supporting services]
      POL[Policy service<br/>permissions, approvals, grants, audit]
      EXP[Experience service<br/>experience + private memory]
      PKG[Packages service]
    end
    subgraph INF[Shared infrastructure]
      ISO[Isolation Manager]
      RDM[Resource & Device Manager]
      GW[Agent Gateway]
      RT[Agent runtime<br/>Claude Agent SDK adapter]
      EV[Event bus]
      ST[Storage: PostgreSQL]
    end
    API[REST + WebSocket API]
  end
  subgraph EP[Execution plane: Docker]
    W1[Specialist worker container]
    W2[Feedback check container]
  end
  API --> MA
  MA --> SM & FA & MAM & RM
  SM --> ISO --> EP
  MAM --> RDM
  EP --> GW
```

| Layer | Members | Character |
|---|---|---|
| Pillars | Master Agent, Session Manager, Feedback Agent, MultiAgent Manager, Repo Manager | Core management and orchestration. Each owns specific state and can be tested alone. See [CORE_PILLARS.md](CORE_PILLARS.md). |
| Workers | Frontend Developer, Backend Developer, QA Engineer, DevOps Engineer, AI Engineer, Technical Writer, … | Defined by agent versions (from packages). Run only in the execution plane. Have no code of their own. |
| Supporting services | policy, experience, packages | Business capabilities that pillars call. They never call pillars. |
| Shared infrastructure | Isolation Manager, Resource & Device Manager, Agent Gateway, runtime, events, storage | Technical capabilities. The Resource & Device Manager is a shared service, **not** a sixth pillar. |
| Edges | API, core | The API translates HTTP into pillar commands. `core` holds settings, ids, errors and the clock, and imports nothing. |

## 4. Module layout and dependency rules

Python import package `agentos`, at `backend/agentos/`:

```text
backend/agentos/
  core/                    settings (pydantic-settings, AGENTOS_* env), ids (UUIDv7), errors, clock
  api/                     FastAPI routers, WebSocket endpoint, local token auth
  pillars/
    master_agent/          ProjectStateMachine, TaskGraph, TaskScheduler, planning prompts + schemas
    session_manager/       session lifecycle, checkpoints, recovery, stream ingestion
    feedback_agent/        check runners, review prompt + schema, verdict logic
    multi_agent_manager/   agent registry, roster, assignment, WorkerSpec builder, availability
    repo_manager/          inspection, worktrees, write-scope checks, snapshots, integration
  services/
    policy/                permission policies, grants, approvals, audit log
    experience/            experience records, improvement proposals, private memory
    packages/              package validate / checksum / install / export
  infrastructure/
    isolation/             IsolationManager: the ONLY user of the Docker Engine API
    resources/             ResourceDeviceManager: inventory, capacity, admission
    gateway/               AgentGateway: model proxy, agent API, egress proxy
    runtime/               AgentRuntime protocol
      claude/              ClaudeRuntime: the ONLY importer of claude_agent_sdk
    events/                EventBus, event persistence, WebSocket fan-out
    storage/postgres/      engine, session factory, ORM models, repositories
  runner/                  agentos-runner: the entrypoint INSIDE agent containers (its own small image)
```

Dependency rules, enforced by import-linter (`uv run lint-imports`, part of `scripts/check.sh`). M2.1 enforces the layers rule and the SDK and Docker boundaries; the other three are deferred ([ADR 0012](decisions/0012-python-tooling-and-ids.md)):

| Rule | Reason |
|---|---|
| `core` imports nothing from `agentos`. | It is the foundation; cycles start here. |
| `pillars.*` may import `services`, `infrastructure` and `core`. A pillar imports another pillar only through that pillar's `interface` module (Protocols and DTOs). | Pillars stay independently testable and swappable. |
| `services` and `infrastructure` never import `pillars`. | Dependencies point downward only. |
| Only `infrastructure.runtime.claude` imports `claude_agent_sdk`. | The SDK is replaceable and testable through a fake runtime. |
| No Pillar imports a concrete Model provider or Agent runtime adapter (today `infrastructure.runtime.claude`; each new adapter is added to the contract). | Pillars depend on the `AgentRuntime` port only ([ADR 0014](decisions/0014-model-providers-and-agent-runtimes.md)). |
| Only `infrastructure.isolation` talks to Docker. | One place enforces container security flags. |
| `services.packages` never reads tables of privacy class P (private). | Exports cannot leak private data by construction. |
| `runner` imports only `core` and the SDK. It ships in the agent image and has no database, git or Docker access. | It runs on the untrusted side. |

Deviations from the structure suggested in the Phase 1 brief:

| Brief | Here | Reason |
|---|---|---|
| `backend/api`, `backend/core`, … | `backend/agentos/api`, … | The import name becomes `agentos`, not `backend`. It is a standard package layout. |
| `orchestrator/`, `managers/`, `agents/`, `tasks/` | `pillars/<pillar>/` | The owner made the five pillars the organising principle. The state machine and task graph belong to the Master Agent, and evaluation belongs to the Feedback Agent. |
| `memory/`, `evaluation/` | `services/experience/`, `pillars/feedback_agent/` | They are folded into their owners, which avoids two homes for one responsibility. |
| `runtime/claude/` | `infrastructure/runtime/claude/` | Grouped with the other infrastructure. |
| — | `services/policy/`, `infrastructure/{isolation,resources,gateway}/`, `runner/` | Required by the isolation and device-management requirements. |
| `docs/architecture/` | not created | The required documents live at `docs/` root, as the brief's own list names them. |
| Empty module folders | Created in Phase 2 with their first code | No placeholder files. |

## 5. Process model

**One host process** (`agentos serve`) runs everything in the control plane on a single asyncio event loop:

| Component | Listens on | Notes |
|---|---|---|
| UI API (FastAPI + Uvicorn) | `127.0.0.1:${AGENTOS_API_PORT:-58780}` | REST + WebSocket. Serves the built web UI in production. |
| Agent Gateway | `127.0.0.1:${AGENTOS_GATEWAY_PORT:-58787}` | A separate listener and a separate auth domain (per-session tokens). It is reachable from containers only through the relay ([ISOLATION_ARCHITECTURE.md §5](ISOLATION_ARCHITECTURE.md#5-agent-gateway)). |
| Orchestration loop | — | The Master Agent's `tick()` runs per project when events arrive and on a timer. |
| Monitors | — | Container watcher (Docker events), resource sampler, and grant-expiry sweeper. |

- **Concurrency.** No fixed worker pool: the Resource & Device Manager's admission decision limits how many agents run at once ([RESOURCE_AND_DEVICE_MANAGEMENT.md §5](RESOURCE_AND_DEVICE_MANAGEMENT.md#5-admission-scheduling)). The default upper bound is `max_concurrency = 3`, configurable.
- **Blocking work.** git and Docker calls go through `asyncio` subprocesses or async clients, never blocking the loop.
- **No Redis, Celery, Kubernetes or broker.**
  - The durable queue is the `tasks` table, plus `resource_allocations` with status `queued`.
  - The in-process `EventBus` handles live fan-out.
  - The `events` table handles durability and replay.

Supporting containers (from Phase 2, managed by `docker compose`):
- `postgres`, which exists today;
- `agentos-relay`, a tiny TCP relay between the execution network and the gateway.

Agent containers are created and removed on demand by the Isolation Manager.

## 6. Communication

| Kind | Mechanism | Rule |
|---|---|---|
| **Commands** | Async Python calls on a pillar's published Protocol | Flow **down** from the Master Agent. A short list of documented lateral calls is allowed ([CORE_PILLARS.md §2](CORE_PILLARS.md#2-interaction-rules)). |
| **Events** | `EventBus.publish(Event)`, persisted to `events` in the same DB transaction as the state change | Flow **up** and sideways. Pillars react to events and never poll each other's tables. |
| **Queries** | Read-only methods on a pillar's or service's interface | Allowed between any components. Never a direct read of another owner's tables. |
| **UI ↔ backend** | REST for commands and queries. One WebSocket per open project (`/ws/projects/{project_id}?after_event_id=<n>`) for live events | On reconnect the client resumes from the last event id it saw. |
| **Container ↔ control plane** | Session stream: the runner's JSON lines on stdout, read by the Session Manager. Requests: HTTP to the Agent Gateway with the session token. | Containers never reach the database, the Docker socket, git metadata or other containers. |

Event envelope (persisted in `events`):

```json
{
  "id": 18234,
  "type": "repo.workspace.integrated",
  "project_id": "0193…", "task_id": "0193…", "agent_instance_id": null, "session_id": null,
  "actor": "repo_manager",
  "payload": {"workspace_id": "0193…", "commit": "9f1c2ab", "files_changed": 7},
  "created_at": "2026-12-14T18:03:11.402Z"
}
```

Event names follow `<component>.<noun>.<verb-past>`. The full list is in [CORE_PILLARS.md §9](CORE_PILLARS.md#10-event-catalogue).

## 7. The main flow in one picture

How one task goes from ready to done (detail in [AGENT_LIFECYCLE.md](AGENT_LIFECYCLE.md)):

```mermaid
sequenceDiagram
  autonumber
  participant MA as Master Agent
  participant MAM as MultiAgent Manager
  participant RDM as Resource & Device Mgr
  participant RM as Repo Manager
  participant POL as Policy service
  participant SM as Session Manager
  participant ISO as Isolation Manager
  participant C as Worker container
  participant GW as Agent Gateway
  participant FA as Feedback Agent
  MA->>MAM: assign(task)
  MAM->>RDM: request_admission(resources)
  RDM-->>MAM: launch (allocation)
  MAM-->>MA: Assignment(instance, allocation)
  MA->>RM: create_workspace(task, write_paths)
  MA->>POL: issue_grant(instance, task, workspace)
  MA->>SM: start(SessionSpec)
  SM->>ISO: provision(EnvironmentSpec)
  ISO->>C: docker run (limits, mounts, internal network)
  C->>GW: model calls / agent API (session token)
  C-->>SM: JSON-lines stream
  SM->>RM: snapshot() at checkpoints and on completion
  SM-->>MA: event session.completed
  MA->>FA: evaluate(task, workspace)
  FA-->>MA: event feedback.evaluation.completed (pass)
  MA->>RM: integrate(workspace)  (approval first if policy requires)
  MA->>POL: revoke_grant · SM/ISO remove container · RDM release allocation
```

## 8. Local API security

The UI API is a local web server, so it must resist other web pages and processes on the same machine:
- it binds to `127.0.0.1` only;
- `TrustedHostMiddleware` allows only `127.0.0.1` and `localhost`, which defeats DNS rebinding;
- a random per-install API token (generated on first run and stored in `AGENTOS_HOME` with mode 600) is required on every state-changing request and on the WebSocket handshake;
- CORS allows only the UI origin.

The gateway accepts only per-session tokens, never the UI token. Details are in [SECURITY.md](SECURITY.md).

## 9. Data locations

| Data | Where |
|---|---|
| All structured state: projects, tasks, agents, sessions, events, memory, experience, grants, audit | PostgreSQL ([DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)) |
| Task worktrees | `$AGENTOS_HOME/workspaces/<project_id>/<task_id>/` |
| Per-session agent state (SDK transcripts, `CLAUDE_CONFIG_DIR`) | `$AGENTOS_HOME/sessions/<session_id>/claude/` |
| Session spec handed to a container (read-only) | `$AGENTOS_HOME/sessions/<session_id>/session.json` |
| Evaluation reports and logs | `$AGENTOS_HOME/artifacts/<project_id>/` |
| Secrets | Environment / `.env` (mode 600) in Phase 2; the OS keychain later. **Never** in PostgreSQL, packages, events or logs. |

`AGENTOS_HOME` defaults to `~/.agentos`. It is outside the user's repository.

## 10. Configuration

All settings come from environment variables prefixed `AGENTOS_` (plus `POSTGRES_*` and the provider variables), loaded by `pydantic-settings`. `.env.example` is the reference list. The database URL is either `AGENTOS_DATABASE_URL` or assembled from `POSTGRES_*`, `AGENTOS_DB_HOST` and `AGENTOS_DB_PORT`, with the `postgresql+psycopg` driver. Changing only these values moves AgentOS between local Docker and a remote PostgreSQL.

## 11. Frontend

`apps/web` is a Vite + React + TypeScript + Tailwind CSS single-page app with eight sections ([PRODUCT_REQUIREMENTS.md §9](PRODUCT_REQUIREMENTS.md#9-user-interface)). In development, Vite proxies `/api` and `/ws` to the backend. In production, FastAPI serves the built assets. State comes only from the API and event stream; there are no mock data paths in production code. The visual direction is in [design/](design/README.md).

## 12. Technology stack

These versions were checked on 2026-12-14 against PyPI, npm and Docker Hub. Phase 2 pins them in lock files.

| Area | Choice | Version |
|---|---|---|
| Backend language | Python | 3.13 (`claude-agent-sdk` declares support up to 3.13; the dev machine has 3.15.2, so Phase 2 uses `uv` to install 3.13) |
| Web framework | FastAPI / Uvicorn | 0.168.1 / 0.57.0 |
| Settings and validation | pydantic / pydantic-settings | 2.14.4 / 2.16.4 |
| ORM / migrations | SQLAlchemy / Alembic | 2.1.10 / 1.20.1 |
| PostgreSQL driver | psycopg 3 (sync and async) | 3.3.10 |
| Agent runtime | claude-agent-sdk | 0.2.193 |
| Database | PostgreSQL (`postgres:18-alpine`) | 18.7 |
| Containers | Docker Engine API (via Docker Desktop on macOS) | Desktop 29.9.3, Compose v5.7.0 on the dev machine |
| Tests | pytest / pytest-asyncio / httpx / pytest-playwright / playwright | 9.2.0 / 1.5.0 / 0.29.0 / 0.10.0 / 1.66.0 |
| Lint and types | ruff / mypy | 0.17.7 / 2.4.1 |
| YAML | PyYAML | 6.0.4 |
| Frontend | react / react-dom / react-router | 19.3.1 / 19.3.1 / 8.5.4 |
| Frontend build | vite / @vitejs/plugin-react / typescript | 8.4.3 / 6.3.1 / 7.0.2 |
| Styling | tailwindcss / @tailwindcss/vite | 4.3.5 / 4.3.5 |

**Decided in M2.1 (2026-12-15, [ADR 0012](decisions/0012-python-tooling-and-ids.md)):**
- build backend: hatchling 1.33.0;
- import-linter 2.17.

**Libraries to decide in Phase 2 (not yet chosen):**
- a Docker client: the official `docker` SDK versus `aiodocker` versus the CLI;
- a host metrics library (`psutil` is the default candidate).

Each needs a version check and a one-line ADR note.

## 13. Deployment variants

| Variant | Database | Supported |
|---|---|---|
| Local (default) | `docker compose` PostgreSQL on `127.0.0.1` | Phase 2 |
| Remote database | Any PostgreSQL ≥ 16 via `AGENTOS_DATABASE_URL` with `sslmode=require` | Phase 2 (configuration only) |
| Linux host | Same, plus a Linux-specific gateway binding ([ISOLATION_ARCHITECTURE.md §12](ISOLATION_ARCHITECTURE.md#12-security-limitations)) | Designed for, not tested; next after the Desktop Beta ([ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md)) |
| Windows 11 | Same, through Docker Desktop with the WSL2 backend | Desktop Beta ([ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md)). Superseded text: "Not a v1 target" |
