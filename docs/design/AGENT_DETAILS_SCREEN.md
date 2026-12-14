# Design reference: Agent details screen

- **Source:** the owner's design idea, received 2026-12-14 as a screenshot in the conversation (dark theme).
- **Image:** not saved in the repository yet. It was shared without a file on disk. Save it as `docs/design/agent-details-concept.png`.
- **Status:** design direction for M2.9. Nothing is built, and every value in the image is sample data.

## 1. What the screen shows

A full page for **one specialist in one project**, reached from the agent network (breadcrumb "Projects › Atlas Dashboard › Agent details", and a **Back to network** button at the bottom). It is the full-page form of the agent inspector in [PROJECT_WORKSPACE_SCREEN.md](PROJECT_WORKSPACE_SCREEN.md), with logs and events added.

**Header:** "Specialist / Atlas Dashboard", the name **Frontend Developer**, and a **Running** status chip.

**Centre column:**
- **Current assignment** `AT-03`: the title "Implement dashboard shell", its description ("…Work in the assigned branch; integration is handled by Repo Manager."), and three chips: "Depends on AT-01", "Branch feat/atlas-frontend", "Started 14:21".
- **Skills & tools:** skills React, TypeScript, Responsive UI, Accessibility; tools pnpm, Git, Playwright.
- **Execution logs**, labelled "stdout + events":

  | Time | Label | Detail |
  |---|---|---|
  | 14:21:37 | TASK_ASSIGNED | AT-03 |
  | 14:21:44 | WORKTREE_MOUNTED | atlas/frontend |
  | 14:21:52 | DEPENDENCIES_READY | pnpm install · cached |
  | 14:22:08 | WORKING | DashboardLayout.tsx |
  | 14:22:16 | CHECKPOINT_SAVED | session-014/03 |

- **Recent events**, newest first: "Checkpoint saved by Session Manager" (14:22:16), "Dashboard layout work started" (14:22:08), "Registered by MultiAgent Manager" (14:21:31).

**Right column ("Agent runtime"):**
- **Environment:** Version 1.8.2; Runtime "Container · Node 22"; Environment `env-atlas-fe-03`; Workspace `atlas/frontend`; Branch `feat/atlas-frontend`; Package "Local package".
- **Effective permissions:** Filesystem "Workspace read/write"; Network "Denied"; Git "Assigned branch"; Secrets "None".
- **Resource allocation:** CPU 0.7 / 2 cores; RAM 1.2 / 4 GB; Disk 0.4 / 1 GB, each with a bar.
- A **Manage resource limits** button.

The split matches the architecture: the centre is the work (task, skills, activity), the right column is the execution grant and the resource allocation of one container ([ISOLATION_ARCHITECTURE.md §6](../ISOLATION_ARCHITECTURE.md#6-execution-grants)).

## 2. Where each element's data comes from

The page is about one `agent_instances` row (an agent version deployed in one project). Each owner answers through its read-only queries; the API composes them and never reads another owner's tables ([CORE_PILLARS.md §2](../CORE_PILLARS.md#2-interaction-rules), rule 3).

| Element | Source (owner) |
|---|---|
| Name | `agent_instances.display_name`, e.g. "Frontend Developer #1" (MultiAgent Manager) |
| Status chip | `agent_instances.status` (`working` → Running, `idle` → Idle, `provisioning` → Starting, `suspended` → Unavailable with `unavailable_reason`, `retired` → Retired); Queued when the task's allocation is `queued` (Resource & Device Manager) |
| Assignment key, title, description | `tasks.key`, `title`, `description` for the task whose `agent_instance_id` is this instance (Master Agent) |
| "Depends on AT-01" | `task_dependencies` (Master Agent) |
| "Started 14:21" | `tasks.started_at` (Master Agent) |
| Skills | `agent_skills` names of the instance's `agent_versions` row (MultiAgent Manager). Tags such as React and TypeScript are the manifest's `keywords`, from `package_installations.manifest` (Packages service). |
| Tools | the grant's `tools_allowed` (Policy service); see G5 |
| Execution logs | the session's stream and its events; see G7 |
| Recent events | `events` where `agent_instance_id` is this instance, newest first (event bus) |
| Version | `agent_versions.version` (MultiAgent Manager) |
| Runtime | `execution_environments.kind` and the runner image (`image_digest`) (Session Manager) |
| Environment | `execution_environments.id`, displayed short (Session Manager) |
| Workspace, Branch | `workspaces.path` and `workspaces.branch` (Repo Manager) |
| Package | `agent_versions.source` (`package`, `builtin`, `improvement`, `manual`) and its `package_installations` row (Packages service) |
| Effective permissions | the session's `execution_grants.permissions`: `read_paths`/`write_paths`, `egress_domains`, `secrets` (Policy service) |
| Resource bars: limit | `resource_allocations.cpu`, `memory_mb`, `disk_mb` (Resource & Device Manager) |
| Resource bars: used | live container stats from the resource sampler (`resource_snapshots.containers`) (Resource & Device Manager) |

Live updates come over the project's WebSocket. The page filters the project's events to this instance and its current session.

## 3. Differences from the current documents

| # | Mockup | Documents today | Proposed handling |
|---|---|---|---|
| G1 | Filesystem "Workspace read/write" | The workspace is mounted **read-only**. Only the task's `write_paths` are writable ([ISOLATION_ARCHITECTURE.md §4.3](../ISOLATION_ARCHITECTURE.md#43-mounts)). | Copy: "Read: workspace · Write: `src/layout/`, …", listing the granted paths. The current copy overstates the agent's access. |
| G2 | Network "Denied" | Every container reaches the model gateway, and the grant may allow more egress (the reference package can request `registry.npmjs.org`) | As [D5](PROJECT_WORKSPACE_SCREEN.md#3-differences-from-the-current-documents-to-resolve-before-m29): "Model gateway only", or the list of allowed domains with their expiry. |
| G3 | Git "Assigned branch", and Git among the tools | Agents have **no git**. The image has no git binary, `.git` is masked, and the package denies `git *`. The Repo Manager makes snapshots and integrates on the host ([ADR 0010](../decisions/0010-container-isolated-execution-plane.md)). | Copy: "Git: none · Repo Manager commits to the task branch". Remove Git from the tools. The assignment description already says integration is the Repo Manager's job. |
| G4 | Workspace `atlas/frontend`, branch `feat/atlas-frontend` (one per role) | One workspace **per task**, on branch `agentos/<slug>/task-<short-id>` | As [A4](RUN_ACTIVITY_PANEL.md#3-differences-from-the-current-documents): show the task's worktree and branch. |
| G5 | Tools "pnpm, Git, Playwright" | Agent tools are SDK tools from the grant (`Read`, `Edit`, `Write`, `Glob`, `Grep`, `Bash` with denied commands). pnpm and Playwright are programs in the runner image. The planned image has Node.js and Python, not Playwright browsers ([ISOLATION_ARCHITECTURE.md §4.2](../ISOLATION_ARCHITECTURE.md#42-container-template)). | Two rows: **Agent tools** from the grant, and **Toolchain** from labels recorded on the runner image at build time (M2.7). Whether the image ships Playwright browsers (size, QA role) is decided with the role set in M2.12. |
| G6 | "DEPENDENCIES_READY · pnpm install · cached" while Network is "Denied" | Installing dependencies needs registry egress, which the reference package lists as optional and approval-gated. Per-project dependency caches are a planned efficiency option ([ISOLATION_ARCHITECTURE.md §10](../ISOLATION_ARCHITECTURE.md#10-resource-efficiency)). No event marks "dependencies ready". | Show the egress grant when it exists (G2). Report dependency setup as a `session.progress` entry with `kind = setup`. No new event type. |
| G7 | "Execution logs · stdout + events" with labels such as `TASK_ASSIGNED`, next to a separate "Recent events" list | The runner's stdout is the SDK message stream, which the Session Manager reads. It is not stored as rows: the transcript is kept under `$AGENTOS_HOME/sessions/<id>/claude/`, and the database holds `session.progress` and other events. The labels are not event types. | **Execution log** = this session: live stream summaries (tool calls, files touched) while it runs, replayed from the transcript afterwards. **Recent events** = `events` for this instance. Map the labels: TASK_ASSIGNED → `workforce.agent.assigned`; WORKTREE_MOUNTED → `repo.workspace.created` + `isolation.environment.started`; WORKING → `session.progress`; CHECKPOINT_SAVED → `session.checkpointed`. Or merge both into one list with a filter: owner's choice. |
| G8 | "Registered by MultiAgent Manager" | The event is `workforce.agent.recruited` | Copy: "Recruited by MultiAgent Manager". |
| G9 | Disk 0.4 / 1 GB | The disk limit applies to the container's **scratch volume**. Writes to the bind-mounted workspace land on the host disk and are protected by the host disk guard, not by the container limit. The default worker request is 1 CPU, 2048 MB, 5 GB disk ([RESOURCE_AND_DEVICE_MANAGEMENT.md §4](../RESOURCE_AND_DEVICE_MANAGEMENT.md#4-capacity-model)). | Label it "Scratch disk". The sample 2 CPU / 4 GB worker fits only once on the development machine's 7.7 GiB Docker VM (as noted for the project workspace). |
| G10 | **Manage resource limits** on a running agent | Admission sums **allocated** limits, and grants are never widened in place: a change means a checkpoint, a new admission and a restart from the checkpoint ([ISOLATION_ARCHITECTURE.md §6](../ISOLATION_ARCHITECTURE.md#6-execution-grants)). | The button opens the limits dialog ([RESOURCES_SCREEN.md](RESOURCES_SCREEN.md)) for this role in this project; the new limits apply to the next session. Offer "Restart with new limits" (checkpoint → admission → resume) only for a running agent, and say that it restarts. |
| G11 | No cost, budget, model or controls | The PRD's Workforce question includes what agents are **costing** ([W2](WORKFORCE_SCREEN.md#3-differences-from-the-current-documents)). Sessions record `model`, `spent_usd`, `budget_usd`, `turns`, `recovery_count`. The user can revoke a grant from the Workforce or Resources screen. | Add: model; spend against budget for the session and the instance; attempt number and recoveries; and two actions, **Interrupt** (checkpoint, then stop) and **Revoke permissions**. |
| G12 | Environment `env-atlas-fe-03`, checkpoint `session-014/03` | Environments and sessions have UUIDs only | As [A2](RUN_ACTIVITY_PANEL.md#3-differences-from-the-current-documents): show `<task key> · attempt N`, and the checkpoint's `seq`. No schema change. |

None of these needs a schema change. G7 (one list or two) and G10 (restart from this page) are the owner's choices. The others are copy fixes or follow decisions already listed in [README.md](README.md#decisions-these-designs-raise).
