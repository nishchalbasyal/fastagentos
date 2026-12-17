# AgentOS — Development Roadmap

- **Status:** Phase 1 complete (2026-12-14). M2.1 complete (2026-12-15); M2.2, M2.3 and M2.4 are next, built in parallel. Progress is tracked in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md), and the next step is in [NEXT_PHASE_HANDOFF.md](NEXT_PHASE_HANDOFF.md).

Principle: build a reliable local workforce first, an independent distribution platform second. Each milestone is a thin vertical slice with its own acceptance test. Pillars are built and tested **independently** before they are joined. Do not jump ahead to later phases.

## Phase 1: Architecture and foundation ✅

The architecture documents, 11 ADRs, the repository skeleton, a verified PostgreSQL runtime with backup and restore, a platform isolation probe, and the reference agent package. Details: [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## Phase 2: Local AgentOS core

**Exit criteria:** the four success criteria in [PRODUCT_REQUIREMENTS.md §10](PRODUCT_REQUIREMENTS.md#10-phase-2-success-criteria-v1-local-core).

**Owner priority (2026-12-14): the five core pillars first, specialist roles later.** Phase 2 builds and tests the Master Agent, Session Manager, Feedback Agent, MultiAgent Manager and Repo Manager before anything else. During Phase 2, the only specialist is the existing reference package, `agent_templates/frontend-developer/`, which is enough to exercise the pillars end to end. All other roles (backend, QA, DevOps, AI Engineer, technical writer, …) come in M2.12.

The order:
1. Infrastructure.
2. Each pillar on its own, against fakes of the others.
3. The Master Agent joins them in an end-to-end run with a fake runtime.
4. Only then the isolation plane, so real specialists can run.
5. Then resources, the UI, hardening and experience.
6. Then more roles.

**Safety gate:** until M2.7, specialists run **only against `FakeRuntime`**. The only real model calls before M2.7 are host sessions with `tools=[]` (for example Master Agent planning), in opt-in tests. No tool-using agent ever runs on the host.

```mermaid
flowchart LR
  M1[M2.1 Foundation] --> M2[M2.2 Session Manager]
  M1 --> M3[M2.3 MultiAgent Manager]
  M1 --> M4[M2.4 Repo Manager]
  M2 --> M5[M2.5 Feedback Agent]
  M2 & M3 & M4 & M5 --> M6[M2.6 Master Agent + core E2E on fakes]
  M6 --> M7[M2.7 Isolation plane + first real specialist]
  M7 --> M8[M2.8 Resource & Device Mgr]
  M7 --> M9[M2.9 API + Web UI]
  M8 --> M10[M2.10 Recovery hardening]
  M9 --> M11[M2.11 Private experience]
  M7 --> M12[M2.12 Specialist roles]
```

| Milestone | Builds | Acceptance (all automated unless marked) |
|---|---|---|
| **M2.1 Foundation** | `uv` + Python 3.13; root `pyproject.toml` with the verified versions; `agentos.core` settings; storage (async engine, session factory); first Alembic revision (`events`, `user_settings`, `projects`); `EventBus` with transactional persistence; `agentos serve` with `GET /api/health` (DB check); import-linter rules from [SYSTEM_ARCHITECTURE.md §4](SYSTEM_ARCHITECTURE.md#4-module-layout-and-dependency-rules); `scripts/check.sh` (ruff, mypy, pytest) | `uv run pytest` green; the migration upgrades and downgrades on the isolated compose DB; `/api/health` reports the DB ok; the import-linter passes; `verify-foundation.sh` is still green |
| **M2.2 Session Manager** (pillar) | `AgentRuntime` Protocol, `FakeRuntime`, `ClaudeRuntime` (`claude-agent-sdk` 0.2.193); `sessions`, `checkpoints`; host sessions with `tools=[]`, `setting_sources=[]`, per-session `CLAUDE_CONFIG_DIR`, `output_format`, `max_turns`, `max_budget_usd`; **SDK-in-container probe** (`scripts/probe-sdk-container.sh`): the SDK's CLI in a linux/arm64 container reaching the model through a minimal host proxy, with streaming | unit tests with `FakeRuntime` (completion, failure, budget, checkpoint); **opt-in** real test: one structured-output call within a budget, with cost recorded; **opt-in** probe passes, which retires the biggest isolation risk early without building the isolation plane; a measured cost and latency note in the status |
| **M2.3 MultiAgent Manager** (pillar) | package validator + installer for local files ([AGENT_PACKAGE_SPEC.md §15](AGENT_PACKAGE_SPEC.md#15-installation-validation)); registry (`agents`, `agent_versions`, `agent_skills`); roster proposal; recruitment (`agent_instances`); assignment; `WorkerSpec`. Admission goes through the Resource & Device Manager's `admit()` interface, implemented for now by a **fixed-concurrency policy** (`max_concurrency`, default 3, plus each version's resource defaults); M2.8 replaces it with the full manager. **Only the reference package is installed.** | installs the reference package; rejects tampered, symlinked or forbidden-content packages; roster gaps are reported for roles with no package; one task per instance; the concurrency limit is respected; `WorkerSpec` golden-file tests |
| **M2.4 Repo Manager** (pillar) | inspect, prepare, worktrees, `write_paths`, snapshot, `verify_scope`, diff, `overlapping_changes`, integrate (`--no-ff`), conflicts, deliver (approval-gated), reconcile | real-git tests in temp repos, including: **a repository hook that would write a marker file does not run**; a dirty base branch is refused; a conflict leaves the integration branch unchanged; a scope violation is detected |
| **M2.5 Feedback Agent** (pillar) | verdict synthesis, review sessions through the Session Manager, `evaluations`, `human_feedback`; checks run through a `CheckRunner` interface. Until M2.7 the check runner is a fake, and review sessions use `FakeRuntime`. | fixture repos and scripted check results produce `pass`, `needs_changes`, `fail` (scope) and `error` (check crash) as specified; a flaky test is re-run once |
| **M2.5.1 Provider and runtime seam** | [ADR 0014](decisions/0014-model-providers-and-agent-runtimes.md) and [ADR 0016](decisions/0016-capability-based-workforce.md) in code, backward compatible, no second runtime adapter: neutral runtime contract (`state_dir`, `resume_ref`, `runtime_session_ref`, a usage mapping, `provider` and `runtime` ids); runtime capabilities on the port, filled by `ClaudeRuntime` and `FakeRuntime`; the Session Manager's state directory named by runtime; migration 0007 (no data loss); package format v1alpha2 with v1alpha1 still accepted; OpenAI key patterns in the secret scanner | `scripts/check.sh` green; existing M2.2/M2.3 tests unchanged in meaning; an import contract that no Pillar imports a provider or runtime module; a v1alpha1 and a v1alpha2 package both install |
| **M2.6 Master Agent + core end to end** (pillar) | `ProjectStateMachine`, discovery, planning with validation (required capabilities, acceptance criteria, reviewer, suggested workflow; [ADR 0016](decisions/0016-capability-based-workforce.md)), capability-based recruitment with a Roster per Task and gaps shown at approval, plan + roster + budget approval, `tick()`, event handling, re-dispatch on conflict, budget escalation | `tick()` property and table tests; **all five pillars together** in CI: description → plan → approval → tasks run by `FakeRuntime` specialists → evaluated → integrated, with real PostgreSQL and real git; opt-in: real host-session planning |
| **M2.6s Starter skills and Specialists** | a minimum library of capability-tagged packages (for example Backend Developer, QA Engineer, Technical Writer, Code Reviewer) and engineering skills (discovery, specification, task breakdown, TDD, review, debugging, documentation), pulled forward from M2.12. Text only: open to outside contributors | each package passes v1alpha2 validation; the matcher recruits it for a Task needing its capabilities |
| **M2.7 Isolation plane + first real specialist** | `agentos/agent-runner` image + `agentos-runner`; `IsolationManager` (template, verify-after-create, cleanup, reconcile); `AgentGateway` (provider-tagged model routes per [ADR 0015](decisions/0015-provider-neutral-gateway-and-runner-images.md), Anthropic adapter first; model proxy with streaming, token auth, hard budget 402, agent API: progress); `agentos-relay` + `agentos-exec` in compose; policy service grants (issue, revoke, expire) + `access_audit_log`; container sessions in the Session Manager; the real container `CheckRunner` | a container session completes through the gateway; the test asserts **no API key in the container env**; in-suite probes: no internet, no host, no PostgreSQL, no Docker socket; the budget is cut at 402; revocation stops the session; containers are removed after; **opt-in real E2E:** a small fixture project from description to ≥ 2 tasks done by the reference specialist, evaluated and integrated (PRD §10.1) |
| **M2.7b OpenAI provider and Codex runtime** | OpenAI as a **Model provider** (API key first, then Sign in with ChatGPT); the Codex app-server as an **Agent runtime** in its own runner image, reaching OpenAI only through the gateway's OpenAI route ([ADR 0015](decisions/0015-provider-neutral-gateway-and-runner-images.md)); OS keychain storage for refresh tokens | the same container probes as M2.7 pass for the Codex image; no credential in the container; a runtime that cannot enforce a grant is refused |
| **M2.8 Resource & Device Manager** | inventory (macOS and Windows adapters; Windows adds the WSL2 VM capacity domain, [ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md)), snapshots, `resource_policies`, full admission (replacing the fixed-concurrency policy behind the same interface), pressure + AIMD, device feasibility checks, `resource_allocations` | table-driven admission tests (fits, queue, reduce, reject, GPU on macOS, aging); a real OOM is detected with a tiny limit; Docker-down gives `reject` with a reason |
| **M2.9 API + Web UI** | REST + WebSocket with replay; local token, Host allowlist, CORS; Vite + React + Tailwind app; approvals inbox; screens per the owner's designs in [design/](design/README.md), after the open differences there are resolved | Playwright E2E: create project → answer → approve plan → watch tasks → approve delivery (with the fake runtime); no placeholder data paths |
| **M2.9b Desktop beta** | a short spike comparing desktop shells (Tauri, Electron, others) for macOS and Windows, recorded in ADR 0018; the shell around the M2.9 UI: prerequisite checks (Docker Desktop, Git), backend start and supervision, quit/shutdown/sleep forwarding, tray, updater with a mandatory update signature; the managed backend runtime (pinned uv, private Python 3.13 env from the lockfile); the backend lifecycle API (drain, status, reconcile); onboarding with the provider key in the OS secret store; unsigned macOS and Windows installers on GitHub Releases ([ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md)) | install → onboarding → the M2.9 Playwright flow passes inside the desktop app on macOS and on Windows; an update with a valid signature installs and a tampered one is refused; quit mid-run → no API calls after quit, Sessions Interrupted on next launch |
| **M2.10 Recovery hardening** | reattach to live containers, checkpoint resume, recovery commits, the expiry sweeper, the reconcile sweeps | kill tests: the backend killed mid-task resumes without repeating committed steps (PRD §10.2); a container killed is retried from its checkpoint; Docker restarted → recovered |
| **M2.11 Private experience** | `experience_records`, `memory_entries` + `/agent-api/v1/memory/search`, improvement proposals with local benchmark runs, accepting → a new version, rollback | the proposal → benchmark → accept → new version → rollback cycle; memory scoping tests (an agent cannot read another project's memory) |
| **M2.12 Specialist roles** | the built-in set the owner chooses (the designs show Backend Developer, QA Engineer, DevOps Engineer, AI Engineer; earlier plans also had Technical Writer). Each role is a package with instructions, skills, permissions and at least one benchmark. **No pillar code changes**: a new role is data. | each package passes validation and its benchmark locally; the roster proposes it for matching plan roles |
| **M2.13 Claude Code subscription mode** (gated) | only if [ADR 0017](decisions/0017-claude-code-subscription-mode.md) is accepted after Anthropic's written confirmation: the spike, then the optional host-side runtime for tool-less Pillar Sessions | the spike proves sign-in without AgentOS touching credentials; built-in tools off; one Session at a time |

> M2.9b row superseded in part by [ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md). Superseded text: "a Tauri shell around the M2.9 UI that starts and stops `agentos serve` and checks Docker; first-run onboarding; signed macOS builds and updates; an ADR for the desktop shell. The Python back end is not bundled yet", acceptance "a signed update installs". M2.10 must be complete before the stable release that follows the Beta.

**Cross-cutting in every milestone:**
- update [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) with real commands and results;
- keep `scripts/verify-foundation.sh` green;
- add each owner's tables in that milestone's migration;
- an ADR note for every new library: Docker client, metrics library, import-linter.

## Phase 3: AgentOS Hub (separate repository)

User accounts and namespaces; package publishing with static verification; versioning and yanking; download with digest; search and filtering by role, skill and keyword; changelogs; evaluation reports; contributor and contribution history; ratings (if decided). Design: [COMMUNITY_HUB_ARCHITECTURE.md](COMMUNITY_HUB_ARCHITECTURE.md).

Before it starts, decide on package signing, hosting and the final product name.

## Phase 4: Local and community integration

Pull, install and update agents from the Hub; publish improved versions (export review + token); verify packages (local digest + Hub metadata); roll back versions; synchronise community metadata (`hub_package_cache`, ETag); opt-in evaluation reports.

## Later (unscheduled)

- OS keychain for the Hub token (the model credential moves to the Desktop Beta, [ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md)).
- gVisor or microVM runtimes.
- Linux support validation: now **next** after the Desktop Beta ([ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md)).
- Per-session networks.
- Mediated `docker.ops` for DevOps agents.
- Per-service secret-injection proxies.
- Embeddings for memory.
- A Hub-operated verification runner (open decision).
