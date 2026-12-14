# 0009. Five core pillars; specialists are data-defined workers

- Status: Accepted
- Date: 2026-12-14

## Context

The owner set the Master Agent, Session Manager, Feedback Agent, MultiAgent Manager and Repo Manager as the fundamental pillars of the system: core management and orchestration subsystems, not ordinary specialist agents. Each must be independently testable, with defined responsibilities, interfaces, events, state ownership and failure handling.

## Decision

- The five pillars are top-level packages under `agentos/pillars/`. The full contract is in [CORE_PILLARS.md](../CORE_PILLARS.md).
- **Ownership:** each pillar exclusively writes its own tables. Others use its interface.
- **Communication:**
  - commands flow down from the Master Agent;
  - an explicit, short list of lateral calls is allowed;
  - events flow up;
  - read-only queries are allowed between any components.
- **All model sessions run through the Session Manager.**
- **Specialist agents are workers defined by data** (agent versions from packages), not by code. The MultiAgent Manager builds a `WorkerSpec`; the Session Manager runs it.
- **Supporting services and shared infrastructure are explicitly not pillars:** policy, experience, packages, the Isolation Manager, the Resource & Device Manager, the gateway, the runtime, events and storage.

## Consequences

- Adding a new specialist role is a package, not a code change.
- Each pillar has a fake, and can be tested with no Docker, database or network.
- The layout replaces the brief's suggested `orchestrator/`, `managers/` and `agents/` folders ([SYSTEM_ARCHITECTURE.md §4](../SYSTEM_ARCHITECTURE.md#4-module-layout-and-dependency-rules)).

## Alternatives considered

- **Pillars as LLM agents talking to each other in natural language.** Rejected: not testable, not recoverable, and injection-prone ([ADR 0004](0004-deterministic-orchestration.md)).
- **A code class per specialist role.** Rejected: roles must be portable packages ([ADR 0007](0007-agent-package-format.md)).
