# 0003. Claude Agent SDK behind an AgentRuntime adapter

- Status: Superseded by [0014](0014-model-providers-and-agent-runtimes.md)
- Date: 2026-12-14

## Context

The brief names the Claude Agent SDK as the initial AI execution engine. Facts from the official documentation, read 2026-12-14 (code.claude.com/docs/en/agent-sdk):
- The Python package is `claude-agent-sdk` 0.2.193. It bundles a native Claude Code binary. Its classifiers go up to Python 3.13.
- It provides:
  - sessions with `resume` and `fork_session`;
  - Python hooks `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `UserPromptSubmit`, `Stop`, `SubagentStart`, `SubagentStop`, `PreCompact`, `PermissionRequest`, `Notification`;
  - permission modes and `can_use_tool`;
  - in-process MCP tools;
  - `max_turns` and `max_budget_usd` (a client-side estimate that can overshoot);
  - `output_format` (JSON schema);
  - `env`, `cwd`, `setting_sources`, `tools` and `disallowed_tools`;
  - a pluggable `session_store`.
- **Authentication:** "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK." The supported methods are an API key (`ANTHROPIC_API_KEY`), Amazon Bedrock, Claude Platform on AWS, Google Vertex and Microsoft Foundry.
- Claude Code (and so the SDK) honours `ANTHROPIC_BASE_URL` and `ANTHROPIC_AUTH_TOKEN` (sent as `Authorization: Bearer`). This allows a credential-injecting gateway.
- **Terms:** "Use of the Claude Agent SDK is governed by Anthropic's Commercial Terms of Service." The Python repository's LICENSE file is MIT.
- **Branding:** products must not be called "Claude Code" or mimic it; "{YourAgentName} Powered by Claude" is allowed.

## Decision

1. Model execution goes through an `AgentRuntime` Protocol. `infrastructure/runtime/claude/ClaudeRuntime` is the only module that imports `claude_agent_sdk`. Tests use `FakeRuntime`.
2. AgentOS supports API-key and cloud-provider authentication only. The credential lives in the host process. Containers reach the model through the Agent Gateway ([ADR 0010](0010-container-isolated-execution-plane.md)).
3. Every SDK session runs with:
   - `setting_sources=[]`, so the user's personal `~/.claude` settings, skills and memory never leak into agents;
   - a per-session `CLAUDE_CONFIG_DIR` under `$AGENTOS_HOME/sessions/<id>/claude`;
   - `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`;
   - explicit `cwd`, `max_turns` and `max_budget_usd`.

   This follows Anthropic's hosting guidance.
4. Session transcripts stay in that per-session directory (the default JSONL store). A PostgreSQL `session_store` is deferred: containers must not reach the database, and checkpoints in PostgreSQL already make recovery independent of transcripts.
5. Backend Python is 3.13.
6. Product naming: "AgentOS Powered by Claude"; never "Claude Code".

## Consequences

- Users pay per token with their own key or provider. Budgets are a core feature.
- Swapping or adding a runtime later only touches one module.
- Open question for legal review before distributing binaries or installers: how the Commercial Terms of Service and the MIT LICENSE interact for redistributing the SDK and its bundled binary. Until resolved, AgentOS depends on the SDK as a normal package dependency and does not vendor or re-host the binary.

## Alternatives considered

- **Calling the Messages API directly and building our own agent loop.** Rejected for v1: it would re-implement file editing, search, shell and context management that the SDK provides and the models are trained to use.
- **claude.ai subscription login.** Not permitted for third-party products without approval.
- **SDK `session_store` in PostgreSQL.** Deferred (see Decision 4).
