# 0015. Provider-neutral Agent Gateway and one runner image per runtime

- Status: Accepted
- Date: 2026-12-16
- Supersedes: [0010](0010-container-isolated-execution-plane.md)

## Context

[ADR 0010](0010-container-isolated-execution-plane.md) set the execution boundary: one container per Session, a credential-injecting Agent Gateway, grants, an egress allowlist, and no credentials in containers. It assumed one provider (Anthropic) and one runtime (the Claude Agent SDK):
- one model route;
- one metering format;
- one runner image, `agentos/agent-runner`.

[ADR 0014](0014-model-providers-and-agent-runtimes.md) makes AgentOS provider-agnostic, with OpenAI and the Codex app-server planned after M2.7. The gateway and runner are not built yet (M2.7). Changing the design now costs a document. Changing it after M2.7 costs a rewrite.

This ADR restates ADR 0010 in full, so that the boundary is defined in one place, with two changes marked **(changed)**.

## Decision

- **Control plane:** the host process (Pillars, services, infrastructure). See [ISOLATION_ARCHITECTURE.md §3](../ISOLATION_ARCHITECTURE.md#3-control-plane-components-isolation-decisions) for the per-component isolation level.
- **Execution plane:** one ephemeral container per Session (Specialist work, Feedback check, Feedback review).
  - **(changed) One runner image per Agent runtime.** `agentos/agent-runner` (Claude Agent SDK) is the first. A later image carries the Codex app-server. Each image contains its runtime, so the runtime's tools execute *inside* the boundary.
  - Every image keeps the same hardening:
    - non-root, read-only root filesystem, all capabilities dropped, `no-new-privileges`;
    - CPU, memory and pids limits;
    - no devices;
    - network `agentos-exec` (internal), whose only peer is `agentos-relay`.
- **Agent Gateway** (a host listener):
  - **(changed) Model routes are tagged by Model provider**, for example `/model/anthropic/...` and `/model/openai/...`. Each provider has an upstream adapter that injects the credential and a metering adapter that turns usage into one usage record and cost. The hard budget is enforced per Session across providers.
  - The agent API (backend-mediated, grant-checked).
  - An HTTPS CONNECT egress allowlist.
  - Containers authenticate with a per-Session bearer token, stored only as a hash.
  - The gateway only ever holds credentials that the provider permits a third-party product to hold ([ADR 0014](0014-model-providers-and-agent-runtimes.md)). It never holds or injects subscription credentials.
- **Execution grants:**
  - each one is the intersection of the package declaration, role policy, project policy and task grant;
  - issued per Session and revoked at its end;
  - never widened in place.
  - A runtime that cannot enforce a grant's tool permissions is refused for that Session ([ADR 0014](0014-model-providers-and-agent-runtimes.md) runtime capabilities).
- **Repository:**
  - the worktree is mounted read-only, with `write_paths` read-write;
  - `.git` is masked;
  - commits and merges happen on the host through the Repo Manager, with git hooks disabled.

## Consequences

- Docker is required for Specialist execution.
- No model credential ever enters a container. The budget is enforced at the gateway, not by a client estimate.
- Agents cannot use git themselves. History operations are the Repo Manager's job.
- New components to build in M2.7:
  - the Isolation Manager;
  - the gateway, with the Anthropic adapter first;
  - the first runner image;
  - the relay.

  The OpenAI adapter and the Codex image follow in M2.7b.
- Each new runtime needs its own image, its own grant-to-runtime permission mapping, and its own probe tests (no internet, no host, no database, no Docker socket, no credential in the environment).
- Known limitations are documented in [ISOLATION_ARCHITECTURE.md §12](../ISOLATION_ARCHITECTURE.md#12-security-limitations):
  - the shared VM kernel;
  - exfiltration through the allowlist;
  - Linux gateway binding;
  - unverified non-Anthropic provider paths.

## Alternatives considered

Carried from ADR 0010, unchanged:
- **SDK on the host, with only tool execution in containers (custom MCP tools replacing Read/Edit/Bash).** Rejected: it re-implements the built-in tools the models are trained on, and leaves the agent process itself on the host. This rejection also covers any runtime and any subscription mode ([ADR 0017](0017-claude-code-subscription-mode.md) is limited to tool-less Pillar Sessions for this reason).
- **Claude Code's built-in OS sandbox (Seatbelt / bubblewrap) instead of containers.** Not chosen as the primary boundary: containers give one uniform boundary for files, network and resources across macOS and Linux. It may be added later as an inner layer.
- **The API key inside containers.** Rejected: it violates the credential requirement.
- **gVisor or microVMs.** Stronger, but not available by default on Docker Desktop for macOS. A documented upgrade path.
- **Per-agent long-lived containers.** Rejected for resource efficiency. Containers live for one Session.

New:
- **One universal runner image containing every runtime.** Rejected: a larger attack surface and image size, and each runtime's update would rebuild all of them.
- **A separate gateway process per provider.** Rejected: budgets, grants and audit must be enforced in one place.
