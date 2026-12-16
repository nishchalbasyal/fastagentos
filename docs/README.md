# AgentOS documentation

## Start here

Read these three first, in order:

1. [The project README](../README.md): what AgentOS is, in one paragraph.
2. [IMPLEMENTATION_STATUS.md §1](IMPLEMENTATION_STATUS.md#1-current-state-in-one-paragraph): what exists today.
3. [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md): the order the milestones are built in (the diagram near the top).

Keep [GLOSSARY.md](../GLOSSARY.md) at hand: the project's core words, a line or two each.

After that, read only what your task needs. The documents below are grouped by when they matter. Most of them describe the full design, including parts that will not be built for months.

## Needed now: the core pillars (M2.2 to M2.6)

| Document | What it answers |
|---|---|
| [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md) | What AgentOS and AgentOS Hub must do, for whom; §10 holds the Phase 2 success criteria |
| [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) | How the local system is structured: planes, modules, flows, stack |
| [CORE_PILLARS.md](CORE_PILLARS.md) | The five pillars: responsibilities, interfaces, events, state, failures, tests |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Every table, owner, privacy class, index and constraint |
| [AGENT_LIFECYCLE.md](AGENT_LIFECYCLE.md) | Identity chain, state machines, end-to-end execution flow, recovery |
| [AGENT_PACKAGE_SPEC.md](AGENT_PACKAGE_SPEC.md) | The portable agent package format (M2.3 installs and validates packages) |
| [SECURITY.md](SECURITY.md) | Threat model, credentials, permissions, data flows |

## Later milestones: skip until then

| Document | Needed from | What it answers |
|---|---|---|
| [ISOLATION_ARCHITECTURE.md](ISOLATION_ARCHITECTURE.md) | M2.7 (M2.2's container probe is an early check) | Control plane vs execution plane, containers, gateway, grants |
| [RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md) | M2.8 (M2.3 uses only its admission interface) | Device permissions, capacity monitoring, admission scheduling |
| [design/](design/README.md) | M2.9 | The owner's screen designs (project workspace, Workforce, Agent library), mapped to the architecture |
| [AGENT_EXPERIENCE.md](AGENT_EXPERIENCE.md) | M2.11 | Private vs community experience and the improvement pipeline |
| [COMMUNITY_HUB_ARCHITECTURE.md](COMMUNITY_HUB_ARCHITECTURE.md) | Phase 3 | The future AgentOS Hub and its API contract |

## Planning and progress

| Document | What it answers |
|---|---|
| [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) | Phases 1–4 and the Phase 2 milestones |
| [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) | The source of truth for what is done, verified and pending |
| [NEXT_PHASE_HANDOFF.md](NEXT_PHASE_HANDOFF.md) | Where Phase 2 work continues |

## Reference

- [decisions/](decisions/README.md): Architecture Decision Records (ADRs). Read one when you wonder why something is the way it is.
- [development/LOCAL_SETUP.md](development/LOCAL_SETUP.md): running the database, backup, restore, verification.
- [superpowers/](superpowers/): milestone implementation plans. The Phase 1 design brief and plan and the M2.1 plan are finished work, kept as history.
