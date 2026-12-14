# 0001. Modular monolith for the local application

- Status: Accepted
- Date: 2026-12-14

## Context

AgentOS runs on one user's computer. It needs a web UI, a REST + WebSocket API, long-running orchestration, git operations, Docker control and a database. The brief forbids requiring Redis, Kubernetes or microservices. Users install it themselves, so every extra process or service is something that can be misconfigured.

## Decision

One backend Python process (`agentos serve`) on the host contains the whole control plane:
- the five pillars;
- the supporting services;
- the shared infrastructure, including the Agent Gateway as a second listener;
- the API.

Module boundaries are strict and enforced in code:
- pillars talk through published Protocols and events;
- each table has one owning module;
- an import-linter test enforces the dependency rules in [SYSTEM_ARCHITECTURE.md §4](../SYSTEM_ARCHITECTURE.md#4-module-layout-and-dependency-rules).

The only other processes are PostgreSQL and a TCP relay (both via Docker Compose) and the ephemeral agent containers.

## Consequences

- Simple install and debugging: one process, one log, one event loop.
- In-process event bus and calls; no broker.
- Boundaries must be kept by discipline and tests, not by the network.
- A crash takes down the whole control plane at once. Recovery therefore relies on durable state (the DB, checkpoints) and on containers surviving the backend restart ([ISOLATION_ARCHITECTURE.md §9](../ISOLATION_ARCHITECTURE.md#9-failure-handling)).
- Splitting a component out later is possible: its Protocol becomes a client.

## Alternatives considered

- **Microservices per pillar.** Rejected: operational burden on end users, explicitly ruled out by the brief, and nothing to scale independently on one machine.
- **Celery / Redis task queue.** Rejected: the tasks table plus asyncio gives durable queueing for one machine without an extra service.
