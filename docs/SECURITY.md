# AgentOS — Security and Privacy

- **Status:** security design, Phase 1 (2026-12-14). The only security controls that **exist today** are in the database foundation:
  - PostgreSQL bound to `127.0.0.1`;
  - a mandatory generated password;
  - `.env` with mode 600, git-ignored;
  - backups with mode 600, git-ignored;
  - restore guarded by `--yes`.

  These are verified by `scripts/verify-foundation.sh`. Everything else below is the design that Phase 2 implements.
- **Detail lives in:** [ISOLATION_ARCHITECTURE.md](ISOLATION_ARCHITECTURE.md) (containers, gateway, grants) and [RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md) (device permissions, capacity). This document is the overview and threat model. It links instead of repeating.

## 1. Stance

- **Local-first and private by default.** No telemetry, no mandatory accounts, no automatic uploads.
- **Deny by default.** Agents get nothing they were not granted for the task at hand, and grants are enforced by mechanism, not by prompts.
- **Model output is untrusted input.** Agents can be steered by prompt injection from repository files, web pages, dependencies or package instructions. The design assumes an agent may act hostile within its grant, and limits what that can do.
- **Humans approve consequential actions.** The approval list is in §6.

## 2. What leaves the machine

| Data | Destination | When | Control |
|---|---|---|---|
| Prompts and the context agents read (task text, file contents, command output) | the configured model provider: Anthropic API, Amazon Bedrock, Claude Platform on AWS, Google Vertex AI or Microsoft Foundry | every model call | **Inherent to using a hosted model.** That provider's terms and data policies apply. The UI and README state this plainly. Budgets cap the volume. |
| Package archives (allowlisted agent definitions only) | AgentOS Hub | only when the user explicitly publishes (Phase 4) | two explicit actions plus a review of the exact contents ([AGENT_EXPERIENCE.md §4](AGENT_EXPERIENCE.md#4-from-private-to-community-two-explicit-actions)) |
| Benchmark score reports | AgentOS Hub | only if the user opts in | scores and versions only |
| HTTPS requests to allowlisted domains (e.g. a package registry) | that domain | only if a grant includes it, which needs approval | gateway CONNECT allowlist ([ISOLATION_ARCHITECTURE.md §5](ISOLATION_ARCHITECTURE.md#5-agent-gateway)) |
| Anything else | — | never | no telemetry; containers have no other route out |

## 3. Trust boundaries

1. **User ↔ AgentOS UI/API.** A local web server, protected against other local web pages (§8).
2. **Control plane ↔ execution plane.** Containers are untrusted. Their only channels are the stdout stream (data) and the Agent Gateway (authenticated, grant-checked).
3. **AgentOS ↔ model provider.** Authenticated with the user's credentials, held only in the control-plane process.
4. **AgentOS ↔ the user's repository.** git runs on the host with hooks disabled. Repository content is never executed on the host.
5. **AgentOS ↔ community packages.** Packages are untrusted declarative content, validated and permission-reviewed before install.

## 4. Threat model

| # | Asset | Threat | Controls | Phase |
|---|---|---|---|---|
| T1 | Model API key / provider credentials | theft by an agent or a package | never in containers; the gateway injects them; containers hold only a per-session token stored as a hash; no secrets in the DB, events or logs | 2 |
| T2 | User's repository | destructive changes (prompt-injected `rm -rf`, rewriting history) | read-only mount except `write_paths`; no `.git` in containers; agents have no git; history operations by the Repo Manager only; delivery to the user's branch needs approval; the user's checkout is never touched | 2 |
| T3 | Host OS | an agent runs commands on the host | agents run only in containers; no Docker socket; no host mounts beyond the scoped worktree; `--cap-drop ALL`, `--read-only`, non-root | 2 |
| T4 | Host OS | repository-controlled code (git hooks, fsmonitor, build scripts) runs on the host | git with `core.hooksPath=/dev/null`, `core.fsmonitor=false`; the Repo Manager never runs project code; checks run in containers | 2 |
| T5 | Private code and data | exfiltration over the network | internal network with no route out; egress only to allowlisted domains via the gateway, each approved. Residual risk within allowed domains ([ISOLATION_ARCHITECTURE.md §12](ISOLATION_ARCHITECTURE.md#12-security-limitations)). | 2 |
| T6 | Other agents' work | cross-agent interference | one container and one worktree per session; mounts limited to its own worktree and session directory; overlap serialisation of `write_paths` | 2 |
| T7 | Database | agents reading or modifying state | no network route from containers to PostgreSQL; no DB credentials in containers; data reachable only through the grant-checked agent API | 2 |
| T8 | Local UI/API | CSRF or DNS rebinding from a malicious web page; other local processes | bind `127.0.0.1`; Host-header allowlist; per-install API token on mutations and the WebSocket; strict CORS | 2 |
| T9 | Gateway | open proxy or budget bypass | session tokens only; route allowlist; per-session hard budget (HTTP 402); CONNECT only to grant domains; rate limits | 2 |
| T10 | Host resources | exhaustion (memory, disk, CPU) by agents | admission control with reserves; per-container limits; pressure-driven suspension; disk guards ([RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md)) | 2 |
| T11 | Devices (camera, microphone, USB, GPU) | unauthorised access | not passed to containers; impossible on Docker Desktop for macOS; approval-gated passthrough on Linux in future | 2 |
| T12 | Community package | malicious instructions or over-broad permissions | declarative only; checksum + schema + forbidden-content validation; `docker`, `host_commands`, `secrets` rejected in v1alpha1; permission review and diff; policy intersection caps it | 2 (files), 4 (Hub) |
| T13 | Private experience | leakage through export | allowlist export; the packages service cannot read class-P tables; secret, path and fingerprint scanners; exact-content review | 4 |
| T14 | Backups | leakage of private data | mode 600; git-ignored; documented as private | **1 (exists)** |
| T15 | Database port | network exposure | published on `127.0.0.1` only; generated password required | **1 (exists)** |
| T16 | Secrets in logs and events | accidental capture | redaction of known secret patterns before persisting events; tokens never logged; `.env` never read into events | 2 |
| T17 | AgentOS supply chain | a compromised dependency | lock files with hashes (`uv.lock`, `package-lock.json`); pinned images by digest for the runner; minimal dependencies | 2 |
| T18 | Session token | reuse after session end | the token is revoked with the grant; expiry; hash lookup on every request | 2 |

## 5. Credentials management

- **Phase 2:**
  - Model credentials come from the environment or `.env` (mode 600, created by `scripts/init-env.sh` for the database password; the user adds the API key).
  - The backend reads them at start and keeps them **only in the gateway's memory**.
  - Agent SDK sessions receive `ANTHROPIC_BASE_URL` (the gateway) and a per-session `ANTHROPIC_AUTH_TOKEN`, never the real key.
- **Desktop Beta** ([ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md)): onboarding stores the model credential in the OS secret store (macOS Keychain; Windows Credential Manager; Secret Service on Linux when Linux is supported), in an item AgentOS creates and owns, with a Settings screen to replace or remove it. The environment and `.env` stay as the developer path. *Superseded text:* "**Later:** the OS keychain (macOS Keychain; libsecret on Linux) for the model credential and the Hub token, plus a Settings screen to set them." The Hub token still comes later.
- **Never:** hardcoded secrets; secrets in PostgreSQL, packages, events, logs, `session.json`, transcripts or exports.
- **Authentication methods** ([ADR 0014](decisions/0014-model-providers-and-agent-runtimes.md)): only the methods each **Model provider** officially permits for third-party products.
  - **Anthropic:** API key or a cloud provider.
  - **OpenAI:** API key; later, Sign in with ChatGPT.
- **Red lines, for every provider.** AgentOS never:
  - extracts or copies credentials from the Keychain or another program's credential files;
  - impersonates an official client;
  - routes subscription credentials through an unsupported integration;
  - puts any subscription credential into a container or the Agent Gateway.
- **Not supported:** offering claude.ai login inside AgentOS. Anthropic's Agent SDK documentation: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK." The only subscription path under consideration is the narrow, off-by-default mode in [ADR 0017](decisions/0017-claude-code-subscription-mode.md) (Proposed).
- **Rotation:** a key change takes effect on backend restart. Active session tokens are unaffected, because they never contained the key.

## 6. Permissions and approvals

The permission model is summarised here; the detail is in [ISOLATION_ARCHITECTURE.md §6](ISOLATION_ARCHITECTURE.md#6-execution-grants) and [RESOURCE_AND_DEVICE_MANAGEMENT.md §2](RESOURCE_AND_DEVICE_MANAGEMENT.md#2-host-device-permission-model).
- Everything is denied by default.
- The effective grant per session is `package declaration ∩ role policy ∩ project policy ∩ task grant`.
- Grants expire and can be revoked.
- Every grant, denial, approval, revocation and expiry is written to `access_audit_log`.
- Enforcement is by container configuration, kernel mounts, the network and the gateway. The in-container `PreToolUse` hook is defence in depth.

**Operations that always require human approval (default policy):**

| Operation | Notes |
|---|---|
| The project plan, roster and budget | before any specialist work |
| A budget increase (session, instance or project) | nothing spends past a limit while waiting |
| Delivery: merging the integration branch into the user's branch | always |
| Pushing to any remote | not supported in v1; approval-gated when added |
| Writes outside the task's `write_paths` | requires a new grant |
| Adding a dependency (`dependency.add`) | packages declare it in `approval_required` |
| A new egress domain | per domain, per grant |
| Device access (camera, microphone, USB, GPU) | rejected on macOS v1; approval-gated in future |
| `docker.ops`, `host.command` | rejected in v1 |
| Installing or updating a package | permission review or diff |
| Publishing a package | export review of the exact files |
| Database restore | CLI `--yes` (exists today) |

**What AgentOS never does automatically:**
- touch the user's checked-out branch or working copy;
- delete or rewrite user branches;
- force-push;
- stash or discard user changes;
- auto-update packages;
- upload anything.

## 7. Controlled git operations

- Only the Repo Manager runs git, on the host, against the user's repository and AgentOS worktrees. Every call uses `-c core.hooksPath=/dev/null -c core.fsmonitor=false`.
- AgentOS creates only `agentos/<slug>/integration` and `agentos/<slug>/task-<id>` branches.
- A project cannot start if the base branch has uncommitted changes. AgentOS never stashes or overwrites.
- Merges use `--no-ff`. A conflict aborts the merge and reports it; there is no automatic conflict resolution on the user's branches.
- Worktrees live under `$AGENTOS_HOME`, outside the user's repository directory.

## 8. Local UI and API

- The API binds to `127.0.0.1:58780`, and the gateway to `127.0.0.1:58787` (a separate auth domain).
- `TrustedHostMiddleware` accepts only `localhost` and `127.0.0.1`, which defeats DNS rebinding.
- A per-install random API token (mode 600 file in `$AGENTOS_HOME`) is required for state-changing REST calls and for the WebSocket handshake, so a malicious web page cannot drive AgentOS (CSRF).
- CORS is restricted to the UI origin.
- There is no remote access. Exposing the UI beyond loopback is a non-goal for v1.

## 9. Community packages

- Packages are declarative and never executed on the host. Fixtures are used only in containers.
- Validation fails closed:
  - integrity is checked by `CHECKSUMS` (the Hub's claim is never trusted);
  - schema;
  - forbidden content;
  - compatibility;
  - `docker`, `host_commands` and `secrets` are rejected.
- The permission summary or diff is reviewed by the user. The installed version is immutable, and the previous version is kept for rollback.
- Instructions from packages are prompts. They cannot widen grants.

## 10. Private memory isolation

- Memory is reachable by agents only through `/agent-api/v1/memory/search`, only with the `memory.read` capability, and only within the grant's project and agent scopes.
- Memory, experience, transcripts and evaluations are class P. They are never exported (§2), and the packages service cannot read them.

## 11. Audit and logging

- `events` (every state change) and `access_audit_log` (every permission decision) are append-only, enforced by database triggers.
- The audit log is never auto-pruned. `session.progress` events are pruned after 30 days by default.
- Known secret patterns (API keys, tokens, private key headers) are redacted from event payloads and logs before writing.

## 12. Backups, version history and rollback

- Backups are private data. They are written with mode 600 and kept out of git (this exists today).
- Agent versions are immutable, and old versions are kept, so a rollback is a selection.
- Plans are versioned.
- Task work lives on separate branches until delivery. Delivery uses `--no-ff` merges, which are revertible.

## 13. Terms, licensing and branding

- AgentOS is licensed under Apache-2.0.
- **Agent SDK terms:** "Use of the Claude Agent SDK is governed by Anthropic's Commercial Terms of Service…" The SDK's Python repository LICENSE file is MIT. **Open item:** a legal review of how these interact before distributing installers or bundling the SDK's native binary. Until then, AgentOS depends on `claude-agent-sdk` as a normal package dependency and does not vendor or re-host it.
- **Branding:** per Anthropic's guidance, AgentOS must not be called "Claude Code" or use Claude Code-like visuals. "AgentOS Powered by Claude" is allowed. AgentOS maintains its own branding.
- **Name:** "AgentOS" is a working name, already used by several unrelated open-source projects. It is an open decision.

## 14. Known limitations and open items

- The container boundary is not a VM boundary. The egress allowlist bounds where data can go, not what is sent. Agents can damage files within their write scope. The Linux gateway binding is untested. See [ISOLATION_ARCHITECTURE.md §12](ISOLATION_ARCHITECTURE.md#12-security-limitations).
- `fs.execute` and `fs.delete` cannot be separated from write at the kernel level on Docker bind mounts. They are enforced by tool rules and post-hoc scope checks ([RESOURCE_AND_DEVICE_MANAGEMENT.md §2](RESOURCE_AND_DEVICE_MANAGEMENT.md#2-host-device-permission-model)).
- Package signing is not in v1alpha1.
- OS keychain integration arrives with the Desktop Beta ([ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md)); it was planned for after Phase 2.
- A vulnerability disclosure process must be defined before the first public release.
- The interaction between the SDK's Commercial Terms and its MIT license needs legal review.
