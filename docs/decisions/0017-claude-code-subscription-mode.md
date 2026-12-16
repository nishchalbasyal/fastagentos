# 0017. Official Claude Code subscription mode for host Pillar Sessions

- Status: Proposed (decided only after Anthropic confirms in writing; see Gate)
- Date: 2026-12-16
- Depends on: [0014](0014-model-providers-and-agent-runtimes.md), [0004](0004-deterministic-orchestration.md), [0015](0015-provider-neutral-gateway-and-runner-images.md)

## Context

Users with a Claude Pro, Max, Ultra or Team plan want AgentOS to use that plan instead of an API key. [ADR 0014](0014-model-providers-and-agent-runtimes.md) forbids every unofficial way to do so: reading stored credentials, setup-tokens, impersonating Claude Code, or putting subscription tokens in a container or the Agent Gateway.

Anthropic's terms, read 2026-12-16:
- **Forbidden:** third-party products offering claude.ai login, or collecting, storing or intermediating claude.ai tokens.
- **Allowed:** an end user "signing in to the unmodified Claude Code binary with their own Claude subscription, including where a platform hosts Claude Code", under Commercial Terms conditions and for ordinary, individual usage.
- **Conflict:** the same documentation tells Agent SDK developers to use API keys. Only Anthropic can resolve that.

Other constraints:
- [ADR 0010](0010-container-isolated-execution-plane.md) (restated by [ADR 0015](0015-provider-neutral-gateway-and-runner-images.md)) rejected running agents on the host with tools supplied through MCP.
- Specialists therefore stay in containers, and a subscription credential may never enter a container. So a subscription can only ever power **host-side Pillar Sessions**: planning and review, which have no tools today.

## Decision

If, and only if, the Gate below is passed:

1. **Runtime.** An optional runtime, `claude-code-subscription`, starts the **official, unmodified** Claude Code binary as a child process and reads its stream-json events. It is off by default, and the user turns it on in settings.
2. **Scope.**
   - **Allowed:** host-side Pillar Sessions only. That means Master Agent discovery, planning and re-planning, and Feedback Agent review.
   - **Never:** Specialists, check runs, or anything inside a container.
3. **Sign-in.**
   - The user signs in through the binary's own login flow, in one dedicated "Claude account home" that only the binary writes.
   - AgentOS never reads, copies, stores, logs or forwards anything in it, nor the macOS Keychain entries the binary creates.
   - Each Session still gets its own scratch directory, empty setting sources and auto memory off.
4. **Tools.**
   - Built-in tools are disabled.
   - `--strict-mcp-config`, with exactly one MCP server: the AgentOS bridge, authenticated by a per-Session token.
   - Bridge tools are **read-only** (project facts, documents, earlier plans) or **propose-only** (they return a draft that Pillar code validates). No bridge tool changes state ([ADR 0004](0004-deterministic-orchestration.md)).
   - Never `bypassPermissions`. Never the user's own settings, hooks, skills or MCP servers.
5. **Limits.**
   - One subscription Session at a time.
   - A visible notice that it uses the user's Claude plan limits.
   - AgentOS budgets show these Sessions as plan-billed, not priced.
   - A tested binary version range, with a contract test at start-up. An untested version is refused.
6. **Removability.** The mode is one runtime adapter behind the [ADR 0014](0014-model-providers-and-agent-runtimes.md) port. Turning it off, or deleting it, changes no Pillar.

### Gate (all required before Status becomes Accepted)

- Anthropic's written confirmation that this use fits the end-user carve-out.
- The Commercial Terms conditions reviewed and accepted.
- A spike that proves sign-in in a dedicated account home works without AgentOS touching credentials. It runs after M2.6.

## Consequences

- It can reduce the cost of planning and review for subscribers. **It cannot reduce Specialist costs**, which are most of a Project's spend.
- It adds a maintenance burden: Claude Code changes often, and terms changed several times in 2026.
- If the terms change, the adapter is disabled without touching the rest of AgentOS.
- Prompt injection during planning can reach only read-only data and proposals that code validates.

## Alternatives considered

- **Reading Claude Code's stored credentials and calling the API directly, as a third-party tool does.** Rejected: credential extraction and impersonation, both forbidden.
- **Subscription-powered Specialists through a host MCP bridge.** Rejected: [ADR 0010](0010-container-isolated-execution-plane.md) / [ADR 0015](0015-provider-neutral-gateway-and-runner-images.md) keep agents with tools inside containers.
- **Subscription login inside a container, or injected by the gateway.** Rejected: the credential could leak, and the gateway would be intermediating claude.ai credentials.
- **Not offering it at all.** Still the fallback if Anthropic does not confirm. The user can instead use the API credits included in some plans, through a normal API key.
