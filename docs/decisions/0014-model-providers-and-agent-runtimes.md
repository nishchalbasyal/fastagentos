# 0014. Model providers and agent runtimes

- Status: Accepted
- Date: 2026-12-16
- Supersedes: [0003](0003-claude-agent-sdk-runtime.md)

## Context

[ADR 0003](0003-claude-agent-sdk-runtime.md) made the Claude Agent SDK the only AI execution engine, behind an `AgentRuntime` Protocol, with API-key or cloud-provider authentication. That boundary exists in code today (M2.2): the Protocol, `FakeRuntime`, `ClaudeRuntime`, and an import contract that keeps `claude_agent_sdk` inside one module.

The owner has since decided that AgentOS is provider-agnostic, with Anthropic and OpenAI as first-class providers. Three problems with the current shape:
- **Two separate ideas are fused.** "Which company serves the model and how the user signs in" and "which program runs the agent loop" are different. OpenAI's Codex app-server is a different runtime from the Claude Agent SDK. The same runtime can reach different providers (the Claude Agent SDK reaches Anthropic directly or through Bedrock, Vertex or Foundry).
- **The runtime contract carries Claude names:** `config_dir`, `resume_sdk_session_id`, `sdk_session_id`, cache-token fields. The Session Manager also hard-codes a `claude` state directory.
- **There is nowhere neutral to keep** model names, prices, the tier map or auth methods.

Provider terms, read 2026-12-16:
- Anthropic forbids third-party products from offering claude.ai login, routing requests through Free/Pro/Max/Ultra credentials, or collecting, storing or intermediating claude.ai tokens.
- Anthropic permits an end user to sign in to the **unmodified** Claude Code binary with their own subscription, under Commercial Terms conditions. That carve-out is handled separately and narrowly in [ADR 0017](0017-claude-code-subscription-mode.md).
- OpenAI officially offers "Sign in with ChatGPT" to open-source and local applications, limited to the Responses API.

## Decision

1. **Model provider and Agent runtime are separate concepts.**
   - A **Model provider** (Anthropic, OpenAI) owns:
     - its auth methods;
     - its model catalogue;
     - the **Model tier** map (`fast`, `default`, `deep` → a model id);
     - prices;
     - usage normalisation into one usage record and cost.
   - An **Agent runtime** (Claude Agent SDK; later Codex app-server) runs the agent loop and its tools for one Session.
2. **Pillars and Agent packages never name a vendor model.** They ask for a Model tier. The provider resolves it.
3. **The `AgentRuntime` Protocol stays.** It gets neutral names:
   - a runtime-private `state_dir`;
   - an opaque `resume_ref`;
   - `runtime_session_ref`;
   - a usage mapping;
   - `provider` and `runtime` ids on requests and results.
4. **Each runtime publishes static runtime capabilities:**
   - the providers it reaches;
   - structured output;
   - built-in tools;
   - MCP;
   - per-tool permission enforcement;
   - hard budget;
   - resume;
   - where it may run (host Pillar Session, container).
5. **The Session Manager refuses a Session the chosen runtime cannot enforce.** It records the refusal. Unsupported means refused, never silently degraded.
6. **Authentication: only methods each provider officially permits for third-party products.**
   - **Anthropic:** API key; cloud providers (Amazon Bedrock, Claude Platform on AWS, Google Vertex, Microsoft Foundry).
   - **OpenAI:** API key; Sign in with ChatGPT, after the API-key path works.
   - **Anthropic subscription use** is governed only by [ADR 0017](0017-claude-code-subscription-mode.md).
7. **Red lines.** These hold for every provider. AgentOS never:
   - extracts or copies credentials from the Keychain or another program's credential files;
   - impersonates an official client;
   - routes subscription credentials through an unsupported integration;
   - puts any subscription credential in a container or the Agent Gateway.
8. **Carried forward unchanged from ADR 0003:**
   - The Claude Agent SDK is the first runtime. Only its adapter imports `claude_agent_sdk`; tests use `FakeRuntime`.
   - Every SDK Session runs with:
     - `setting_sources=[]`;
     - a per-Session state directory;
     - auto memory off;
     - explicit `cwd`, `max_turns` and `max_budget_usd`.
   - Transcripts stay in that directory.
   - Backend Python is 3.13.
   - Product naming: "AgentOS Powered by Claude", never "Claude Code".
   - The SDK is a normal package dependency, not vendored or re-hosted, until the redistribution question is resolved.
9. **No second runtime adapter is added until M2.7b.** The neutral contract lands first, in M2.5.1, backward compatible.

## Consequences

- Adding OpenAI touches the model layer, one runtime adapter, one runner image and one gateway route. It touches no Pillar.
- The Session Manager's state directory, the `sessions` and `checkpoints` columns, and the runtime request and result types change once (migration 0007 in M2.5.1). Existing data is kept.
- Budgets stay central, because users pay per token or per plan.
- Runtimes differ: Codex's sandbox and approval modes are not the Claude Agent SDK's permission hooks. The runtime capabilities make that difference visible, instead of assumed away.
- Secret scanning must cover every supported provider's key formats (OpenAI's `sk-` and `sk-proj-` keys are added in M2.5.1).

## Alternatives considered

- **Keep ADR 0003 and add OpenAI as a second `if` inside the Claude adapter.** Rejected: it fuses provider and runtime further, and every Pillar would learn vendor names.
- **One generic provider-neutral agent loop of our own, over each vendor's raw API.** Rejected, as in ADR 0003: it re-implements the tools, context handling and loop that each vendor's runtime provides and that their models are trained on.
- **Offering claude.ai login inside AgentOS** (reading Claude Code's stored credentials, setup-tokens, impersonation headers). Rejected: forbidden by Anthropic's terms. A third-party tool does this today; it is not a precedent.
- **Reusing Codex's private ChatGPT OAuth client against `chatgpt.com`.** Rejected: not an official integration.
- **Anthropic Linked billing (Workload Identity Federation).** Rejected for now: it needs a hosted back end, which contradicts local-first. Revisit only if AgentOS adds a hosted service.
