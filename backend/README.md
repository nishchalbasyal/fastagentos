# backend — AgentOS control plane (Python)

Python 3.13, FastAPI, SQLAlchemy, Claude Agent SDK. Import package: `agentos` (in `backend/agentos/`).

- **Status:** M2.1 (Foundation) is done: `agentos.core` (settings, UUIDv7 ids, errors, clock), `agentos.infrastructure.storage.postgres` (async engine, models), `agentos.infrastructure.events` (EventBus), `agentos.api` and `agentos serve`. Pillars and services start with M2.2. Details: [IMPLEMENTATION_STATUS.md](../docs/IMPLEMENTATION_STATUS.md).
- **Module map, dependency rules and pillar layout:** [SYSTEM_ARCHITECTURE.md](../docs/SYSTEM_ARCHITECTURE.md) and [CORE_PILLARS.md](../docs/CORE_PILLARS.md). They are not repeated here, so they cannot drift.
- **Never** import `claude_agent_sdk` outside `agentos/infrastructure/runtime/claude/`.
