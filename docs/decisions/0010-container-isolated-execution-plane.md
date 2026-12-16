# 0010. Container-isolated execution plane with a credential-injecting Agent Gateway

- Status: Superseded by [0015](0015-provider-neutral-gateway-and-runner-images.md)
- Date: 2026-12-14

## Context

The owner requires that every agent operate within a defined execution boundary:
- no unrestricted access to the host, other agents, unauthorized files, credentials or the database;
- a separate control plane and execution plane;
- Docker containers as the initial isolation mechanism;
- least privilege per project, role and task;
- no Docker socket and no host filesystem mounts.

Anthropic's Agent SDK secure-deployment guidance recommends:
- running the agent inside the boundary with `--cap-drop ALL`, `--read-only` and no direct network;
- a proxy outside the boundary that injects credentials and enforces an egress allowlist.

The platform was probed on the development machine on 2026-12-14 ([ISOLATION_ARCHITECTURE.md §13](../ISOLATION_ARCHITECTURE.md#13-verification-evidence)):
- containers on an `internal` network cannot reach the internet or the host;
- they can reach a `127.0.0.1` host service through a relay container.

## Decision

- **Control plane:** the host process (pillars, services, infrastructure). See [ISOLATION_ARCHITECTURE.md §3](../ISOLATION_ARCHITECTURE.md#3-control-plane-components-isolation-decisions) for the per-component isolation level.
- **Execution plane:** one ephemeral container per session (worker, Feedback check, Feedback review):
  - image `agentos/agent-runner`, which contains the Agent SDK so that Claude Code's tools execute *inside* the boundary;
  - non-root, read-only root filesystem, all capabilities dropped, `no-new-privileges`;
  - CPU, memory and pids limits;
  - no devices;
  - network `agentos-exec` (internal), whose only peer is `agentos-relay`.
- **Agent Gateway** (a host listener): the model proxy with credential injection and a hard budget, the agent API (backend-mediated, grant-checked) and an HTTPS CONNECT egress allowlist. Containers authenticate with a per-session bearer token, stored only as a hash.
- **Execution grants:**
  - each one is the intersection of the package declaration, role policy, project policy and task grant;
  - issued per session and revoked at its end;
  - never widened in place.
- **Repository:**
  - the worktree is mounted read-only, with `write_paths` read-write;
  - `.git` is masked;
  - commits and merges happen on the host through the Repo Manager, with git hooks disabled.

## Consequences

- Docker is required for specialist execution.
- The credential never enters a container. The budget is enforced at the gateway, not by the client's estimate.
- Agents cannot use git themselves. History operations are the Repo Manager's job.
- New components to build: the Isolation Manager, the gateway, the runner image and the relay.
- Known limitations (shared VM kernel, allowlist exfiltration, Linux gateway binding, unverified non-Anthropic provider paths) are documented in [ISOLATION_ARCHITECTURE.md §12](../ISOLATION_ARCHITECTURE.md#12-security-limitations).

## Alternatives considered

- **SDK on the host, with only tool execution in containers (custom MCP tools replacing Read/Edit/Bash).** Rejected: it re-implements the built-in tools the models are trained on, and leaves the agent process itself on the host.
- **Claude Code's built-in OS sandbox (Seatbelt / bubblewrap) instead of containers.** Not chosen as the primary boundary: the owner specified Docker, and containers give one uniform boundary for files, network and resources across macOS and Linux. It may be added later as an inner layer.
- **The API key inside containers.** Rejected: it violates the credential requirement.
- **gVisor or microVMs.** Stronger, but not available by default on Docker Desktop for macOS. A documented upgrade path.
- **Per-agent long-lived containers.** Rejected for resource efficiency. Containers live for one session.
