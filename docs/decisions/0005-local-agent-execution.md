# 0005. Agents execute only on the user's machine

- Status: Accepted (the isolation mechanism is refined by [ADR 0010](0010-container-isolated-execution-plane.md))
- Date: 2026-12-14

## Context

The brief: agent execution remains local, and "AgentOS Hub is NOT the execution environment." Users' code and data must stay private. Development agents need isolated workspaces.

## Decision

- All agent execution happens on the user's computer, under AgentOS's control. The Hub only distributes packages.
- Each task gets its own git worktree and branch under `$AGENTOS_HOME/workspaces/`, managed by the Repo Manager. This isolates *changes*. Security isolation comes from containers ([ADR 0010](0010-container-isolated-execution-plane.md)); a worktree is not a security boundary.
- The original brief asked that Docker sandboxing be addable "without making Docker mandatory for every local operation". This holds:
  - control-plane operations (UI, planning, git, database access from the backend) need no containers beyond PostgreSQL;
  - **specialist execution** uses containers ([ADR 0010](0010-container-isolated-execution-plane.md), following the owner's isolation requirement).

## Consequences

- Privacy by construction: only model inference leaves the machine.
- Capacity is limited to the user's hardware, which the Resource & Device Manager handles ([ADR 0011](0011-resource-and-device-manager.md)).
- Docker is required to run specialist agents.

## Alternatives considered

- **Hosted execution.** Out of scope by the brief.
- **Running agents directly on the host with only worktree isolation.** Rejected by the isolation requirement ([ADR 0010](0010-container-isolated-execution-plane.md)).
