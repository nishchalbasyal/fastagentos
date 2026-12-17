# AgentOS — Product Requirements

- **Status:** Phase 1 baseline, 2026-12-14. Requirements are stated as targets. What is actually built is tracked only in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).
- **Scope:** AgentOS, the local application. AgentOS Hub requirements are listed in §5.10 and designed in [COMMUNITY_HUB_ARCHITECTURE.md](COMMUNITY_HUB_ARCHITECTURE.md).

## 1. Vision

AgentOS is an open-source AI agent workforce that runs on the user's own computer. The user describes what they want to build. A central **Master Agent**:
1. understands the request and asks clarifying questions;
2. writes a plan for approval;
3. recruits specialist agents for the roles the plan needs;
4. delegates and coordinates the work;
5. has results evaluated;
6. records what each agent learned.

Agents have persistent identities, skills, configurations, performance records and experience. Over time, users can publish verified improvements to agents through AgentOS Hub, and other users can pull them.

The guiding principle: **a reliable local workforce first, an independent distribution platform second.** Execution stays local, packages stay portable, user data stays private, and community contributions stay reusable.

## 2. Products and boundaries

| | AgentOS (Product A) | AgentOS Hub (Product B, future) |
|---|---|---|
| What | Local application: UI + backend + PostgreSQL + isolated agent containers | Community website and registry for agent packages |
| Runs agents | **Yes.** Agents run only here. | **Never.** The Hub is not an execution environment. |
| Holds | Projects, tasks, private memory, experience, evaluations, installed packages | Public packages, versions, changelogs, evaluation results, contributor accounts |
| Needs the other | No. Fully useful offline from the Hub. | No. Browsable without AgentOS. |
| Built in | Phase 2 (core) and Phase 4 (Hub integration) | Phase 3 |

## 3. Users

- **Builder (primary).** A developer or technical solo founder with a local git repository and a goal. They want a supervised team of agents to do real work, with visible progress, safe defaults, and control over cost and risk.
- **Contributor (secondary, Phase 3+).** A builder whose agents improved through use. They want to publish a better version and see it adopted.
- **Consumer (secondary, Phase 4).** A builder who wants a proven agent instead of tuning one from scratch.

Single local user. AgentOS v1 has no multi-user accounts. The Hub (Phase 3) has accounts.

## 4. Key user journeys

1. **Build something.** The user starts a project, picks a local repository and describes the goal.
   1. The Master Agent asks clarifying questions, then proposes a plan: milestones, tasks with acceptance criteria, the roles needed, an estimated budget, and the agent roster.
   2. The user approves or edits the plan.
   3. Specialists work in isolated containers on their own branches. The Feedback Agent reviews each result.
   4. The user approves configured high-risk operations, such as merging into their branch.
   5. The user watches progress live and can pause, resume or cancel at any time.
2. **Supervise.** At a glance, the user can see:
   - what the workforce is doing;
   - who owns each task;
   - what is blocked and why;
   - what needs their approval;
   - what is done;
   - what it has cost;
   - how much machine capacity is in use.
3. **Recover.** After a crash, a reboot or a closed laptop, AgentOS resumes from checkpoints without redoing completed work.
4. **Improve an agent.** AgentOS proposes a concrete improvement to an agent's instructions, skills or workflow, backed by evidence from completed work. The user reviews it, and accepting it creates a new local agent version.
5. **Share an agent (Phase 4).** The user exports an agent version as a package, reviews exactly what it contains, and publishes it to the Hub.
6. **Use a community agent (Phase 4).** The user pulls a package, reviews its declared permissions, and installs it. They can roll back to the previous version at any time.

## 5. Functional requirements

Each requirement is one testable statement. IDs are stable. Never renumber them; retire an ID instead of reusing it.

### 5.1 Projects (PROJ)

- **FR-PROJ-1** The user can create a project with a name, a goal description and one local git repository path.
- **FR-PROJ-2** AgentOS refuses a repository path that is not a git repository or has uncommitted changes on the selected base branch, and explains why.
- **FR-PROJ-3** The user can pause, resume and cancel a project. Pausing stops scheduling new work and checkpoints running sessions.
- **FR-PROJ-4** A project shows its status, plan, tasks, budget used and remaining, and recent activity.

### 5.2 Discovery and planning (PLAN)

- **FR-PLAN-1** The Master Agent asks clarifying questions before planning. The user answers them in the UI, and the answers are stored.
- **FR-PLAN-2** The Master Agent produces a plan: milestones, then tasks, each task with a role, acceptance criteria, dependencies, an expected write scope and a resource estimate.
- **FR-PLAN-3** AgentOS rejects a plan that has dependency cycles, unknown roles, or tasks without acceptance criteria. This is checked by code, not by the model.
- **FR-PLAN-4** No specialist work starts until the user approves the plan, the roster and the budget.
- **FR-PLAN-5** Plans are versioned. A re-plan creates a new version that needs approval, and the previous version is kept.

### 5.3 Workforce (WORK)

- **FR-WORK-1** AgentOS ships built-in specialist roles: at least frontend developer, backend developer, QA engineer and technical writer.
- **FR-WORK-2** Each agent has a persistent identity, immutable versions, skills, a permission declaration and a performance history.
- **FR-WORK-3** The MultiAgent Manager proposes a roster that maps each required role to an installed agent version, and reports roles it cannot fill.
- **FR-WORK-4** An agent that becomes unavailable (repeated crashes, exhausted budget, disabled version) is detected, and its task is reassigned or escalated.

### 5.4 Execution (EXEC)

- **FR-EXEC-1** Every specialist session runs in its own ephemeral container, with a dedicated workspace, a session, a permission grant, resource limits and a timeout.
- **FR-EXEC-2** Each project has a cost budget, and every session has a turn limit and a cost limit. Reaching a limit stops the session and asks the user before spending more.
- **FR-EXEC-3** Before an agent starts, AgentOS checks the device's capacity and decides whether to launch, queue, reduce concurrency or reject.
- **FR-EXEC-4** The user can set the maximum concurrency, resource reserves and per-task resource limits.

### 5.5 Repository (REPO)

- **FR-REPO-1** Each task works on its own git branch and worktree. AgentOS never modifies the user's checked-out branch or working copy.
- **FR-REPO-2** A task can change only the paths in its granted write scope. This is enforced by read-only mounts and re-checked before integration.
- **FR-REPO-3** Completed work is recorded as commits on the task branch, made by the Repo Manager on the host.
- **FR-REPO-4** Integration into the project integration branch detects conflicts and blocks the task with the conflict details instead of guessing.
- **FR-REPO-5** Merging into a user branch, pushing to a remote, and deleting branches always require approval.

### 5.6 Sessions (SESS)

- **FR-SESS-1** Session progress (messages, tool calls and costs) streams to the UI live.
- **FR-SESS-2** Sessions checkpoint at defined points. After a crash, AgentOS resumes from the last checkpoint and does not repeat committed work.
- **FR-SESS-3** The user can interrupt any running session.

### 5.7 Evaluation (EVAL)

- **FR-EVAL-1** The Feedback Agent evaluates every completed task using deterministic checks (tests, lint, diff limits) and a model review against the acceptance criteria. The result is `pass`, `needs_changes` or `fail`, with findings.
- **FR-EVAL-2** A `needs_changes` verdict returns the task to its agent with the findings, at most a configurable number of times (default 3), and then escalates to the user.
- **FR-EVAL-3** The user can rate any task result and comment on it. These ratings and comments are stored as human feedback.

### 5.8 Experience and memory (EXP)

- **FR-EXP-1** Every task outcome produces an experience record linked to its agent version, evidence and evaluation.
- **FR-EXP-2** AgentOS proposes agent improvements (to instructions, skills, workflows or configuration) with evidence links. Accepting one creates a new local agent version.
- **FR-EXP-3** Private memory (project facts, user preferences) is retrievable by agents only through the Agent Gateway, and only within the agent's grant.
- **FR-EXP-4** Private experience, memory, conversations and project files are never included in exports.

### 5.9 Packages (PKG)

- **FR-PKG-1** AgentOS can export an agent version as a package in the [package format](AGENT_PACKAGE_SPEC.md).
- **FR-PKG-2** AgentOS can install a package from a file. It verifies checksums and the schema, and it shows the declared permissions before installing.
- **FR-PKG-3** Installing a package version never deletes the previous one. The user can roll back.

### 5.10 Hub (HUB, Phase 3 and 4)

- **FR-HUB-1** The Hub lists, searches (by role and skill) and serves package versions with changelogs and evaluation results.
- **FR-HUB-2** Contributors publish versions with a token. Published versions are immutable and can only be yanked, never deleted.
- **FR-HUB-3** AgentOS can pull, install, update and publish packages through the Hub API, and works fully without it.

### 5.11 Security and permissions (SEC)

- **FR-SEC-1** All agent permissions are denied by default and granted per task, from the agent's declaration, its role, the project and the task. Grants expire and can be revoked.
- **FR-SEC-2** Model credentials and other secrets never enter agent containers.
- **FR-SEC-3** Sensitive operations need explicit approval: the operations in the approval list in [SECURITY.md](SECURITY.md), plus any device access.
- **FR-SEC-4** Every permission decision (grant, denial, approval, revocation, expiry) is written to an append-only audit log the user can view.

### 5.12 User interface (UI)

- **FR-UI-1** The UI provides the eight sections in §9, updates live, and needs no page reload to show progress.
- **FR-UI-2** An approvals inbox lists every pending approval, with its context and the consequence of each choice.
- **FR-UI-3** The UI shows only real data. Never placeholder metrics.

## 6. Non-functional requirements

- **NFR-1 Local-first.** All functions except model inference work without internet access. AgentOS needs no account of its own.
- **NFR-2 Hub-independent.** No AgentOS function depends on the Hub being reachable.
- **NFR-3 Recoverable.** A crash of the backend, a container or the machine loses no more than the work since the last checkpoint, and never corrupts the database.
- **NFR-4 Bounded cost.** No session can spend beyond its grant budget. The gateway enforces this, not only the client-side estimate.
- **NFR-5 Private by default.** No telemetry. No upload of project data except model inference to the provider the user configured.
- **NFR-6 Portable database.** The same schema and migrations run against local Docker PostgreSQL or a remote PostgreSQL, changing configuration only.
- **NFR-7 Host-safe.** AgentOS keeps configurable CPU, memory and disk reserves, and never starts work that would exceed them.
- **NFR-8 Platforms.** *Superseded in part by [ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md):* the Desktop Beta targets macOS 14+ (Apple silicon) and Windows 11 (x64), both with Docker Desktop; Linux with Docker Engine is next. *Original text:* The first target is macOS with Docker Desktop. Linux with Docker Engine must remain possible. Windows is not a v1 target.
- **NFR-9 Observable.** Every state change in the system produces a persisted event, and the UI can replay from any point.
- **NFR-10 Maintainable.** Each pillar and service can be tested in isolation, using fakes of its dependencies.

## 7. Model access and cost

- AgentOS uses the Claude Agent SDK. The user supplies an Anthropic API key, or credentials for Amazon Bedrock, Claude Platform on AWS, Google Vertex AI or Microsoft Foundry.
- claude.ai subscription login is **not** offered. Anthropic's Agent SDK documentation states: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK."
- Usage is billed per token by the provider. Multi-agent work multiplies cost, so budgets (FR-EXEC-2, NFR-4) are a core feature, and the plan approval shows an estimate.
- Prompts and the context agents read are sent to the configured provider. The UI and README say so plainly.

## 8. Out of scope

- Training or fine-tuning model weights. Agents improve through instructions, skills, workflows, tools, memory and configuration.
- Blockchain, cryptocurrency or token mechanics of any kind.
- Multi-user accounts or remote access to the local AgentOS UI.
- Hosted or cloud execution of agents.
- Kubernetes, Redis or a microservice deployment of the local system.
- Using a claude.ai subscription login.

## 9. User interface

Eight sections. The first seven come from the original brief; "Resources" was added on 2026-12-14 for device and resource management. Each section answers one question.

| Section | The question it answers |
|---|---|
| Dashboard | What is my workforce doing right now, and what needs me? (active tasks, pending approvals, blocked items, spend) |
| Projects | What is the plan and status of each project, and which agent owns which task? |
| Workforce | Which agents are on which project, and what are they doing and costing? |
| Agent Experience | How is each agent performing, and what improvements are proposed? |
| Agent Library | Which agents and versions are installed, and where did they come from? (Hub browsing arrives in Phase 4.) |
| Activity | What happened, in order? (the filterable event and audit log) |
| Resources | What hardware is there, what is reserved and used, which containers are running, which permissions are active or pending? |
| Settings | Model provider, budgets, permission policies, resource limits, concurrency, data locations, backups. |

Design rules:
- clarity over decoration;
- every number is real;
- blocked and approval-needed items are always one click away from the Dashboard;
- every agent action traces to a task, an agent and an event.

The owner's screen designs (project workspace, Workforce, Agent library) are in [design/](design/README.md). Their open differences from this document are listed there.

## 10. Phase 2 success criteria (v1 "local core")

1. On a clean macOS machine with Docker Desktop and an API key, a user can take a small real project from description to approved plan to at least two specialist tasks completed, evaluated and integrated into the integration branch. Every specialist runs in a container. *Extended by [ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md): the same holds on a clean Windows 11 machine with Docker Desktop.*
2. Killing the backend mid-task and restarting it resumes the task from its checkpoint, without repeating committed work.
3. No session exceeds its budget, and no container can reach the internet, the host or PostgreSQL except through the gateway. This is proven by automated tests.
4. Every pillar has unit tests that run with no Docker, database or network, and integration tests against real dependencies.

## 11. Open product questions

- **Final product name.** "AgentOS" is used by several unrelated open-source projects.
- **Default model per role** (for example, a cheaper model for review or planning drafts). Decide after the Phase 2 runtime spike measures cost.
- **Whether a minimal "host mode" without containers** should exist for users who cannot run Docker. It is currently not planned (see [ISOLATION_ARCHITECTURE.md](ISOLATION_ARCHITECTURE.md)).
