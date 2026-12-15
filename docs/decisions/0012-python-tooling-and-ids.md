# 0012. Python tooling, UUIDv7 identifiers and the append-only event log

- Status: Accepted
- Date: 2026-12-15

## Context

Milestone M2.1 lays the foundation of the Python backend: the package, the PostgreSQL schema and the event bus. Five choices made there affect every later milestone:
- how the package is built;
- how the module dependency rules in [SYSTEM_ARCHITECTURE.md](../SYSTEM_ARCHITECTURE.md) section 4 are enforced;
- how identifiers are generated;
- how the `events` table is protected;
- how event ids are ordered.

## Decision

- **hatchling 1.33.0** is the build backend. It is pinned in `[build-system]`, and builds the `agentos` package from `backend/`.
- **import-linter 2.17** enforces the section 4 rules in CI (`uv run lint-imports`, part of `scripts/check.sh`). Three contracts: a layers contract (`cli`, `api`, `pillars`, `services` with `infrastructure`, `runner`, `core`), and two forbidden-import contracts (`claude_agent_sdk` only in `infrastructure.runtime.claude`; `docker` and `aiodocker` only in `infrastructure.isolation`). A mutation test copies the package, adds one violating module and checks that each contract fires. Reason: a rule that is only written down drifts, and the test proves the check can fail.
- **UUIDv7 is generated in-house** (`agentos.core.ids`, RFC 9562 section 5.7, counter per section 6.2 Method 1), because Python 3.13 has no `uuid.uuid7`. It moves to the standard library on Python 3.14. Reason: ids are time-ordered, so primary-key indexes stay compact, and ids from one generator are strictly increasing.
- **The `events` table is guarded by triggers** (migration `0001`). `UPDATE` is rejected. `DELETE` is allowed only as a foreign-key cascade from `projects`, detected by trigger depth greater than 1, or for the retention job, which runs `SET LOCAL agentos.events_retention = 'on'` in its transaction. `TRUNCATE` is blocked. Reason: the log is the audit trail and must not be rewritten by accident or by a bug.
- **Event appends take a transaction-scoped advisory lock** (`pg_advisory_xact_lock(EVENTS_APPEND_LOCK_KEY)`), which serialises event-writing transactions. Reason: a sequence hands out ids in call order, not commit order, so a reader that has seen id 10 could miss a later-committed id 9. With the lock, ids are assigned in commit order, and replay after the last seen id is complete.

## Consequences

- A forbidden import fails `scripts/check.sh` with the offending import chain.
- Contracts mark `pillars`, `services` and `runner` as optional layers, and the SDK and Docker contracts name modules that need not be installed, so they work before those modules exist.
- Event-writing transactions are serialised. This costs throughput, which is acceptable for a single-user local application, and the lock is held only from the first `record` call to commit; the bus raises if the caller commits or rolls back the transaction itself, so events should be recorded as the last step.
- Retention of old events needs a dedicated transaction that sets `agentos.events_retention`.
- Three rules from section 4 are not yet enforced and arrive with their modules: pillar-to-pillar imports only through `interface` (M2.3, when two pillars exist); `runner` imports only `core` and the SDK (M2.7; the layers contract already keeps `runner` from importing anything above `core`, and `core` from importing `runner`); `services.packages` never reads privacy class P tables (M2.3).
- The in-house UUIDv7 generator is removed in favour of `uuid.uuid7` when the project moves to Python 3.14.

## Alternatives considered

- **setuptools or uv_build as the build backend.** Not chosen: hatchling is small, supports the `backend/` source layout with one setting, and pinning it makes builds reproducible.
- **A hand-written AST test for the import rules.** Not chosen: import-linter already handles layers, wildcards and optional modules, and is maintained.
- **A third-party UUIDv7 library.** Not chosen: the algorithm is short, and a dependency would be dropped on Python 3.14 anyway.
- **A database sequence for event ids without a lock.** Not chosen: ids would follow call order, not commit order, so live subscribers could skip events.
- **Application-level append-only discipline without triggers.** Not chosen: it would not stop a buggy statement or a manual `UPDATE`.
