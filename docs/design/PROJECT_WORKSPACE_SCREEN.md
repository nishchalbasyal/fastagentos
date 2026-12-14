# Design reference: project workspace screen

- **Source:** the owner's home-screen design idea, received 2026-12-14 as a screenshot.
- **Status:** a design direction for milestone **M2.9** ([DEVELOPMENT_ROADMAP.md](../DEVELOPMENT_ROADMAP.md)). Nothing on this screen is built.
- **Values:** every value in the image is sample data. The real screen shows only real data (FR-UI-3).

![Project workspace concept](project-workspace-concept.png)

## 1. What the screen shows

There are three columns.

**Left: navigation.**
- Workspace switcher, New chat, Projects, Workforce, Agent library, Activity, System resources, Settings.
- At the bottom: device and backend status, and the local profile.

**Centre: one project run.**
- A header with the run number, branch, a status chip and Resume.
- Four stats.
- The **agent network** in three tiers:
  1. Orchestration: the Master Agent.
  2. Management: Session Manager, Feedback Agent, MultiAgent Manager, Repo Manager.
  3. Specialists.
- Below the network, a project chat with the Master Agent.

**Right: the agent inspector** for the selected specialist.
- Its assignment, its environment and permissions, its skills, its live resource use and its recent activity.

The tiers match the architecture exactly: one Master Agent, the four other pillars as management, and specialists as workers ([CORE_PILLARS.md](../CORE_PILLARS.md)). The inspector is the execution grant and the resource allocation of one container, made visible ([ISOLATION_ARCHITECTURE.md §6](../ISOLATION_ARCHITECTURE.md#6-execution-grants)).

## 2. Where each element's data comes from

| Element | Source (owner) |
|---|---|
| Status chip, Pause/Resume | `projects.status`; `MasterAgent.pause/resume` (Master Agent) |
| Tasks complete `2 / 7` | `tasks` by status (Master Agent) |
| Active agents | `agent_instances` in `working` (MultiAgent Manager) |
| Workspaces `4 isolated` | `workspaces` that are active (Repo Manager) |
| Elapsed | the project's `executing` time, from `events` |
| Pillar status lines ("Checkpoint saved", "Delegating · 4 specialists", "Worktrees ready", "Reviewing outputs") | latest events per pillar ([CORE_PILLARS.md §10](../CORE_PILLARS.md#10-event-catalogue)) |
| Specialist node state (Running, Queued, Complete) | the task and session status; "Queued" is an admission `queue` decision ([RESOURCE_AND_DEVICE_MANAGEMENT.md §5](../RESOURCE_AND_DEVICE_MANAGEMENT.md#5-admission-scheduling)) |
| Edge: Communicating | an active session between a pillar and a specialist |
| Edge: Verified handoff | a task dependency whose upstream task passed the Feedback Agent's evaluation |
| Inspector: name, role, version | `agents`, `agent_versions` |
| Inspector: current assignment, dependency | `tasks`, `task_dependencies` |
| Inspector: Runtime, Filesystem, Network | the session's `execution_grants` + container template |
| Inspector: Worktree | `workspaces.branch` |
| Inspector: Skills & tools | `agent_skills` + the grant's tool list |
| Inspector: CPU and RAM `used / limit` | live container stats against `resource_allocations` limits |
| Inspector: Recent activity | `events` for that agent instance |
| "Backend online", "Local device connected" | `GET /api/health`; Docker availability from the Resource & Device Manager |

## 3. Differences from the current documents (to resolve before M2.9)

| # | Mockup | Documents today | Proposed handling |
|---|---|---|---|
| D1 | **Project chat:** "Message Master Agent…" and **New chat** in the navigation | The Master Agent takes structured input only: discovery answers, plan decisions, pause/resume/cancel. There is no free-text channel and no table for messages. | Add a user-message intake, **only if the owner wants chat in v1**: a `project_messages` table owned by the Master Agent; free text is interpreted in a host session that may only *propose* an action (answer, re-plan, pause), which code validates and, where needed, the user approves ([ADR 0004](../decisions/0004-deterministic-orchestration.md)). Owner decision. |
| D2 | **"Run #014"** with branch `feat/atlas-dashboard` | No "run" entity. A project has plan versions, and one integration branch, `agentos/<slug>/integration`. | For now, display a run as an approved plan version (`project_plans`) and show the real integration branch. If several runs per project are wanted, that is a schema change. Owner decision. |
| D3 | Navigation: no **Dashboard**, no **Agent Experience**; **New chat** added | 8 sections ([PRODUCT_REQUIREMENTS.md §9](../PRODUCT_REQUIREMENTS.md#9-user-interface)) | Keep the 8 sections unless the owner changes them. The workspace switcher may serve as the Dashboard entry. |
| D4 | No **approvals inbox** or budget visible | FR-UI-2 (approvals inbox); FR-PROJ-4 (budget used and remaining on the project view) | Add a budget stat to the stats row and an approvals badge in the header. |
| D5 | Inspector shows **Network: Denied** | Every container can reach the model gateway; other egress is allowlisted per grant | Label it "Model gateway only" (or list the allowlisted hosts), so the screen does not overstate the isolation. |
| D6 | Specialist-to-specialist **Verified handoff** edge | Specialists never talk to each other. Work moves through task dependencies, the Repo Manager and the Feedback Agent. | Keep the edge, but define it as a task dependency (§2), not as communication. |
| D7 | Brand **"Conduit"** | "AgentOS" is a working name; the final name is open decision 3 in [IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md#7-open-decisions-owner) | Record "Conduit" as the leading candidate. It has not been checked for existing uses. |
| D8 | Local profile ("Personal workspace") | No accounts in the local product; no mandatory cloud accounts | A local profile only (`user_settings`), with no sign-in. |

The sample inspector shows a 2-core / 4 GB worker. On the development machine's 7.7 GiB Docker VM, only one worker of that size fits at a time ([RESOURCE_AND_DEVICE_MANAGEMENT.md §4](../RESOURCE_AND_DEVICE_MANAGEMENT.md#4-capacity-model)). The default developer worker is 1 CPU / 2 GB.
