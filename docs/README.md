# AgentOS documentation

Start with [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) (what exists) and [NEXT_PHASE_HANDOFF.md](NEXT_PHASE_HANDOFF.md) (where to continue).

## Product and architecture

| Document | What it answers |
|---|---|
| [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md) | What AgentOS and AgentOS Hub must do, for whom |
| [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) | How the local system is structured: planes, modules, flows, stack |
| [CORE_PILLARS.md](CORE_PILLARS.md) | The five pillars: responsibilities, interfaces, events, state, failures, tests |
| [ISOLATION_ARCHITECTURE.md](ISOLATION_ARCHITECTURE.md) | Control plane vs execution plane, containers, gateway, grants |
| [RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md) | Device permissions, capacity monitoring, admission scheduling |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Every table, owner, privacy class, index and constraint |
| [AGENT_LIFECYCLE.md](AGENT_LIFECYCLE.md) | Identity chain, state machines, end-to-end execution flow, recovery |
| [AGENT_EXPERIENCE.md](AGENT_EXPERIENCE.md) | Private vs community experience and the improvement pipeline |
| [AGENT_PACKAGE_SPEC.md](AGENT_PACKAGE_SPEC.md) | The portable agent package format |
| [COMMUNITY_HUB_ARCHITECTURE.md](COMMUNITY_HUB_ARCHITECTURE.md) | The future AgentOS Hub and its API contract |
| [SECURITY.md](SECURITY.md) | Threat model, credentials, permissions, data flows |

## Planning and progress

| Document | What it answers |
|---|---|
| [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) | Phases 1–4 and the Phase 2 milestones |
| [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) | The source of truth for what is done, verified and pending |
| [NEXT_PHASE_HANDOFF.md](NEXT_PHASE_HANDOFF.md) | Exactly where Phase 2 starts |

## Decisions and development

- [decisions/](decisions/README.md): Architecture Decision Records (ADRs)
- [development/LOCAL_SETUP.md](development/LOCAL_SETUP.md): running the database, backup, restore, verification
- [design/](design/README.md): the owner's screen designs (project workspace, Workforce, Agent library), mapped to the architecture
- [superpowers/](superpowers/): the Phase 1 design brief and execution plan these documents were produced from
