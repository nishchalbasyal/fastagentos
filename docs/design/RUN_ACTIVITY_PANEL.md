# Design reference: Run activity panel

- **Source:** the owner's design idea, received 2026-12-14.
- **Status:** design direction for M2.9. Nothing is built, and every value in the image is sample data.

![Run activity panel](run-activity-concept.png)

## 1. What the panel shows

A panel that slides over the current page, titled "Run activity · Atlas Dashboard / Run #014", with a **Close** button. Below it is a newest-first list. Each entry has a time, a title, and the component that produced it with the item it refers to:

| Time | Title | Component · reference |
|---|---|---|
| 14:22:16 | Checkpoint saved | Session Manager · session-014/03 |
| 14:22:08 | UI shell in progress | Frontend Developer · AT-03 |
| 14:21:58 | API task started | Backend Developer · AT-04 |
| 14:21:54 | Schema review queued | Feedback Agent · waiting on AT-04 |
| 14:21:44 | Worktree mounted | Repo Manager · atlas/frontend |
| 14:21:37 | Assignment delegated | MultiAgent Manager · AT-03 |

It is the project's slice of the **Activity** section ([PRODUCT_REQUIREMENTS.md §9](../PRODUCT_REQUIREMENTS.md#9-user-interface)): events filtered by `project_id`, updated live over the WebSocket, and resumed from the last event `id` after a reconnect.

## 2. Where each entry comes from

Every entry is one row of `events` ([DATABASE_SCHEMA.md](../DATABASE_SCHEMA.md)), whose type is listed in the catalogue ([CORE_PILLARS.md §10](../CORE_PILLARS.md#10-event-catalogue)):

| Entry | Event type |
|---|---|
| Checkpoint saved | `session.checkpointed` |
| UI shell in progress | `session.progress` (`summary` is the agent's own progress report) |
| API task started | `master.task.dispatched` and `session.started` |
| Schema review queued | none today (see A3) |
| Worktree mounted | `repo.workspace.created` (and `isolation.environment.started` when the container mounts it) |
| Assignment delegated | `workforce.agent.assigned` |

Times are stored in UTC (`created_at`) and shown in local time.

## 3. Differences from the current documents

| # | Mockup | Documents today | Proposed handling |
|---|---|---|---|
| A1 | Human-readable titles ("UI shell in progress") | Events have a `type` and a `payload`, but no display text | The UI formats each event type into a title and subtitle (one formatter per type, tested against the catalogue). No schema change. |
| A2 | References such as `AT-03` and `session-014/03` | Task keys exist (`tasks.key`, e.g. `T-12`). Sessions have only UUIDs. | Task keys get a project prefix (`AT-03`). Sessions are shown as `<task key> · attempt N`, derived from the order of sessions for the task. No schema change. |
| A3 | "Schema review queued · waiting on AT-04" | The Feedback Agent starts an evaluation when a task reaches `in_review`. There is no "queued" event. | Add `feedback.evaluation.queued`, emitted when a task that will need review is dispatched, if pre-announcing reviews is wanted. Ties in with reviewer profiles ([AGENT_LIBRARY_SCREEN.md](AGENT_LIBRARY_SCREEN.md#3-differences-from-the-current-documents) L5). |
| A4 | Worktree `atlas/frontend` (one per role) | One workspace **per task**, on branch `agentos/<slug>/task-<id>` ([ISOLATION_ARCHITECTURE.md §7](../ISOLATION_ARCHITECTURE.md#7-repository-and-workspace-isolation)) | Keep one per task: that is what makes scope checks and integration per task possible. Display the task branch. |
| A5 | "Run #014" | No run entity | As [PROJECT_WORKSPACE_SCREEN.md](PROJECT_WORKSPACE_SCREEN.md#3-differences-from-the-current-documents-to-resolve-before-m29) D2 |
