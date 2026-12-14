# backend — AgentOS control plane (Python)

Python 3.13, FastAPI, SQLAlchemy, Claude Agent SDK. Import package: `agentos` (in `backend/agentos/`).

- **Status:** not started. Phase 2 creates the package, beginning with milestone M2.1.
- **Module map, dependency rules and pillar layout:** [SYSTEM_ARCHITECTURE.md](../docs/SYSTEM_ARCHITECTURE.md) and [CORE_PILLARS.md](../docs/CORE_PILLARS.md). They are not repeated here, so they cannot drift.
- **Never** import `claude_agent_sdk` outside `agentos/infrastructure/runtime/claude/`.
