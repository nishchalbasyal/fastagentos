# Architecture Decision Records

Each ADR records one decision: its context, the decision itself, its consequences and the alternatives considered. ADRs are immutable once accepted. To change one, add a new ADR that supersedes it, and update the old one's status line.

| # | Decision | Status |
|---|---|---|
| [0001](0001-modular-monolith.md) | Modular monolith for the local application | Accepted |
| [0002](0002-postgresql-in-docker.md) | PostgreSQL 18 in Docker Compose, psycopg 3, no SQLite | Accepted |
| [0003](0003-claude-agent-sdk-runtime.md) | Claude Agent SDK behind an `AgentRuntime` adapter, API-key/provider auth | Superseded by [0014](0014-model-providers-and-agent-runtimes.md) |
| [0004](0004-deterministic-orchestration.md) | Deterministic state machine orchestration; models propose, code decides | Accepted |
| [0005](0005-local-agent-execution.md) | Agents execute only on the user's machine | Accepted |
| [0006](0006-private-and-community-experience-separation.md) | Private and community experience are separated by construction | Accepted |
| [0007](0007-agent-package-format.md) | Directory-based agent package with SHA-256 `CHECKSUMS` | Accepted |
| [0008](0008-community-distribution-via-hub.md) | Separate AgentOS Hub with a versioned REST contract | Accepted |
| [0009](0009-five-core-pillars.md) | Five core pillars; specialists are data-defined workers | Accepted |
| [0010](0010-container-isolated-execution-plane.md) | Container-isolated execution plane with a credential-injecting Agent Gateway | Superseded by [0015](0015-provider-neutral-gateway-and-runner-images.md) |
| [0011](0011-resource-and-device-manager.md) | Resource & Device Manager as shared infrastructure with admission control | Accepted; platform scope superseded in part by [0019](0019-desktop-beta-platforms-and-distribution.md) |
| [0012](0012-python-tooling-and-ids.md) | Python tooling, UUIDv7 identifiers and the append-only event log | Accepted |
| [0013](0013-deferred-foreign-keys.md) | Deferred foreign keys across milestones M2.2–M2.4 | Accepted |
| [0014](0014-model-providers-and-agent-runtimes.md) | Model providers and agent runtimes are separate; officially permitted auth only | Accepted |
| [0015](0015-provider-neutral-gateway-and-runner-images.md) | Provider-neutral Agent Gateway and one runner image per runtime | Accepted |
| [0016](0016-capability-based-workforce.md) | Capability-based Workforce, package v1alpha2, optional workflows | Accepted |
| [0017](0017-claude-code-subscription-mode.md) | Official Claude Code subscription mode, host Pillar Sessions only | Proposed |
| 0018 | Desktop shell framework, decided after the M2.9b spike | Reserved |
| [0019](0019-desktop-beta-platforms-and-distribution.md) | Desktop Beta on macOS and Windows, Linux next; managed backend runtime; narrow OS-specific code | Accepted |

## Template

```markdown
# NNNN. Title

- Status: Proposed | Accepted | Superseded by NNNN
- Date: YYYY-MM-DD

## Context
What forces are at play; what is true today.

## Decision
What we will do.

## Consequences
What becomes easier, harder, or newly required.

## Alternatives considered
Each option and why it was not chosen.
```
