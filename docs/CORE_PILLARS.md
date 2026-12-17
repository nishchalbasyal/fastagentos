# AgentOS — The Five Core Pillars

- **Status:** designed in Phase 1 (2026-12-14). Not implemented. The Python signatures below are the **contract** Phase 2 implements; they are not existing code.
- **Decision record:** [ADR 0009](decisions/0009-five-core-pillars.md).

## 1. What a pillar is

AgentOS has five core management and orchestration subsystems. Everything else either serves them or is managed by them.

| Pillar | Answers | Package |
|---|---|---|
| **Master Agent** | What happens next for this project? | `agentos.pillars.master_agent` |
| **Session Manager** | How does any model session run, stay in budget, checkpoint and recover? | `agentos.pillars.session_manager` |
| **Feedback Agent** | Is this deliverable good enough, and why? | `agentos.pillars.feedback_agent` |
| **MultiAgent Manager** | Who does this task, with which configuration? | `agentos.pillars.multi_agent_manager` |
| **Repo Manager** | Where is the code, and how are changes isolated and integrated? | `agentos.pillars.repo_manager` |

- **Specialist agents are workers, not pillars.** Frontend Developer, Backend Developer, QA Engineer, DevOps Engineer, AI Engineer, Technical Writer and so on are **agent versions**: data built from [agent packages](AGENT_PACKAGE_SPEC.md). The MultiAgent Manager turns one into a `WorkerSpec`, the Session Manager runs it in a container, and the Feedback Agent judges its output. A new role is a new package, not new code.
- **Supporting services and shared infrastructure are not pillars.** These include the policy service, the experience and packages services, the Isolation Manager, the Resource & Device Manager, the Agent Gateway, the runtime adapter, the event bus and storage. Pillars call them; they never call pillars ([SYSTEM_ARCHITECTURE.md §3](SYSTEM_ARCHITECTURE.md#3-component-hierarchy)).
- **"Agent" in a pillar name** means it uses a language model for part of its job. The Master Agent plans with a model, and the Feedback Agent reviews with one. Its control logic is still deterministic code ([ADR 0004](decisions/0004-deterministic-orchestration.md)).

## 2. Interaction rules

1. **Commands flow down from the Master Agent.** Only the Master Agent issues commands to the other four pillars. The exceptions are the lateral calls listed below.
2. **Events flow up.** Pillars report outcomes by publishing events. They never call the Master Agent.
3. **Queries are free, tables are not.** Any component may call another's read-only query methods. **No component reads or writes another owner's tables**; ownership is in §3.
4. **All model sessions go through the Session Manager.** This includes the Master Agent's own planning sessions and the Feedback Agent's reviews. One place enforces budgets, checkpoints and audit.
5. **Pillars call services and infrastructure freely.** Policy, experience, packages, isolation, resources, gateway, events and storage are all available to every pillar.
6. **Imports only through interfaces.** A pillar imports another pillar only through its `interface` module (Protocols and DTOs), so each pillar can be tested with fakes of the others.

**Allowed lateral calls** (pillar → pillar commands other than from the Master Agent). This list is exhaustive. Adding one needs an ADR note.

| Caller | Callee | Call | Why it cannot go through the Master Agent |
|---|---|---|---|
| Session Manager | Repo Manager | `snapshot(workspace_id, message)` | A checkpoint must pair session state with a commit in one step. A round trip through the Master Agent would let the two diverge. |
| Feedback Agent | Session Manager | `start(spec)`, `wait(session_id)` | The Feedback Agent runs its own review sessions (rule 4). |
| Feedback Agent | Repo Manager | `diff`, `verify_scope` (queries) | Read-only, listed for clarity. |
| MultiAgent Manager | Session Manager | `session_view` (query) | Availability tracking reads session outcomes. |

```mermaid
flowchart TB
  MA[Master Agent] -->|commands| SM[Session Manager]
  MA -->|commands| FA[Feedback Agent]
  MA -->|commands| MAM[MultiAgent Manager]
  MA -->|commands| RM[Repo Manager]
  SM -. lateral: snapshot .-> RM
  FA -. lateral: start review session .-> SM
  FA -. query: diff .-> RM
  SM & FA & MAM & RM ==>|events| BUS[(Event bus + events table)]
  BUS ==> MA
```

## 3. State ownership

Only the owner writes its tables. Everyone else uses the owner's interface. Column-level detail is in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).

| Owner | Tables |
|---|---|
| Master Agent | `projects`, `discovery_questions`, `project_plans`, `milestones`, `tasks`, `task_dependencies` |
| Session Manager | `sessions`, `checkpoints`, `execution_environments` |
| Feedback Agent | `evaluations`, `human_feedback` |
| MultiAgent Manager | `agents`, `agent_versions`, `agent_skills`, `agent_instances` |
| Repo Manager | `repositories`, `workspaces` |
| Policy service | `permission_policies`, `execution_grants`, `approvals`, `access_audit_log` |
| Resource & Device Manager | `device_inventory`, `resource_snapshots`, `resource_allocations`, `resource_policies` |
| Experience service | `experience_records`, `improvement_proposals`, `memory_entries` |
| Packages service | `package_installations`, `package_exports`, `hub_package_cache` |
| Event bus | `events` |
| core | `user_settings` |

## 4. Shared types

These live in each owner's `interface` module as frozen Pydantic models. They appear across pillars.

| Type | Owner | Key fields |
|---|---|---|
| `ProjectRequest` | Master Agent | `name`, `goal`, `repo_path`, `base_branch`, `budget_usd` |
| `PlanDraft` | Master Agent | `milestones[]`; `tasks[]`, each with `key`, `title`, `role`, `acceptance_criteria[]`, `depends_on[]`, `write_paths[]`, `resources` (a `ResourceRequest`), `priority` |
| `WorkerSpec` | MultiAgent Manager | `agent_version_id`, `system_prompt`, `skills[]`, `model`, `tools_requested[]`, `permissions_declared`, `default_resources` |
| `Assignment` | MultiAgent Manager | `task_id`, `agent_instance_id`, `decision` (`launch`/`queue`/`reduce`/`reject`), `allocation_id`, `reason` |
| `SessionSpec` | Session Manager | `role` (`master`/`feedback_review`/`feedback_check`/`worker`), `project_id`, `task_id?`, `agent_instance_id?`, `prompt`, `system_prompt`, `output_schema?`, `model`, `max_turns`, `budget_usd`, `timeout_s`, `environment` (`HostEnvironment` or `ContainerEnvironment(workspace_id, grant_id, allocation_id, image, mode)`), `resume_from?` |
| `SessionResult` | Session Manager | `status`, `structured_output?`, `final_text`, `cost_usd`, `turns`, `checkpoint_id?`, `error?` |
| `EvaluationRequest` | Feedback Agent | `project_id`, `task_id`, `workspace_id`, `agent_version_id`, `evaluated_commit`, `acceptance_criteria[]`, `checks[]` (commands), `attempt` |
| `EvaluationResult` | Feedback Agent | `verdict` (`pass`/`needs_changes`/`fail`/`error`), `flags[]`, `findings[]`, `check_results[]`, `evaluation_id` |
| `Workspace` | Repo Manager | `id`, `task_id`, `path`, `branch`, `base_commit`, `write_paths[]` |
| `ExecutionGrant` | Policy service | See [ISOLATION_ARCHITECTURE.md §6](ISOLATION_ARCHITECTURE.md#6-execution-grants) |
| `ResourceRequest` / `ResourceAllocation` | Resource & Device Manager | See [RESOURCE_AND_DEVICE_MANAGEMENT.md §5](RESOURCE_AND_DEVICE_MANAGEMENT.md#5-admission-scheduling) |

## 5. Master Agent

**Purpose:** coordinate one project from goal to delivered result.

**Responsibilities**
- The project lifecycle (`ProjectStateMachine`).
- Discovery: asks clarifying questions through a model session and stores the questions and answers.
- Planning: gets a `PlanDraft` from a model session and validates it in code. Validation covers the DAG (no cycles), known roles, non-empty acceptance criteria, resources within limits, and write paths inside the repository.
- Plan approval: the plan, the roster from the MultiAgent Manager, and the budget estimate go to the user as one approval.
- The task graph and scheduling: the ready-set, priorities, and serialising tasks whose `write_paths` overlap.
- Dispatch: drives the sequence in [SYSTEM_ARCHITECTURE.md §7](SYSTEM_ARCHITECTURE.md#7-the-main-flow-in-one-picture).
- Reacting to the events of the other pillars.
- Re-planning: a new plan version, approved again.
- Escalation to the user through approvals.
- Project-level budget tracking (cumulative spend against the project budget).

**Not responsible for:** running sessions, choosing agents, git, judging quality, or containers.

```python
class MasterAgent(Protocol):
    async def start_project(self, req: ProjectRequest) -> ProjectId: ...
    async def submit_answers(self, project_id: ProjectId, answers: list[DiscoveryAnswer]) -> None: ...
    async def decide_plan(self, project_id: ProjectId, plan_id: PlanId, decision: PlanDecision) -> None: ...
    async def pause(self, project_id: ProjectId) -> None: ...
    async def resume(self, project_id: ProjectId) -> None: ...
    async def cancel(self, project_id: ProjectId) -> None: ...
    async def tick(self, project_id: ProjectId) -> TickResult: ...      # deterministic scheduling step
    async def on_event(self, event: Event) -> None: ...                  # updates task/project state
    async def project_view(self, project_id: ProjectId) -> ProjectView: ...  # query
```

**`tick()` algorithm** (pure decision logic over loaded state; the effects are executed afterwards):
1. If the project is not `executing`, do nothing.
2. Promote `pending` tasks whose dependencies are all `done` to `ready`.
3. Order ready tasks by `(priority desc, ready_at asc)`. Skip any task whose `write_paths` overlap a `running` task's.
4. For each remaining task, call `MultiAgentManager.assign(task)`:
   - `launch`: create the workspace, issue the grant, start the session, mark the task `running`;
   - `queue`: leave it `ready`, and retry on `resources.admission.decided`;
   - `reduce`: stop dispatching in this tick;
   - `reject`: mark the task `blocked` with the reason.
5. When every task is `done`, move the project to `reviewing` and request the final-delivery approval.

**Model usage:** discovery, planning and re-planning sessions run on the **host** with no built-in tools (`tools=[]`). They get only in-process, read-only MCP tools (`get_project_state`, `get_repo_inspection`), and their output must match a JSON schema (`output_format`). Prompts are versioned in code.

**Events emitted:**
- `master.project.state_changed`
- `master.discovery.questions_posted`
- `master.plan.proposed`, `master.plan.decided`
- `master.task.state_changed`, `master.task.dispatched`
- `master.project.escalated`

**Events consumed:**
- `session.*` (completed, failed, interrupted, recovered, budget_exhausted)
- `feedback.evaluation.completed`
- `repo.workspace.integrated`, `repo.workspace.conflicted`
- `workforce.agent.unavailable`
- `policy.approval.resolved`
- `resources.admission.decided`, `resources.pressure.changed`

**Privilege and isolation:** a host process with no filesystem tools. It never reads repository files directly; it uses Repo Manager queries. It cannot start containers except through the Session Manager.

**Failure handling**

| Failure | Detection | Response |
|---|---|---|
| Planning output fails the schema or validation | Pydantic / graph validation | Retry once, feeding back the validation errors. Then escalate with the errors shown. |
| Model session for planning fails | `session.failed` | Retry with backoff (max 2), then escalate. |
| Backend crash mid-transition | — | Each transition and its event are one DB transaction, so state is never half-applied. On start, `tick()` resumes from the stored state. |
| Project budget reached | Spend total ≥ budget | Pause the project and request a budget-increase approval. |
| Task keeps failing evaluation | `attempt` > `max_review_cycles` (default 3) | Block the task and escalate with the findings. |
| Merge conflict | `repo.workspace.conflicted` | Block the task. The next tick re-dispatches it on the new integration HEAD, with the conflict files in the prompt. On a second conflict, escalate. |

**Testing alone:** the state machine and `tick()` are pure functions over a state object. Unit tests use fakes of the other four pillars, the services and an in-memory event bus. Planning prompts are tested with a fake runtime that returns scripted structured outputs.

## 6. Session Manager

**Purpose:** run every model session (master, feedback review, feedback check, worker) safely, within budget and recoverably.

**Responsibilities**
- Session lifecycle.
- Host sessions: master and MultiAgent Manager sessions, run through `AgentRuntime` directly.
- Container sessions: via the Isolation Manager.
- Stream ingestion: the runner's JSON lines become `session.progress` events (messages, tool use, usage).
- Cost accounting: gateway metering is authoritative; the SDK `total_cost_usd` is the cross-check.
- Context monitoring: token usage from the stream, plus compaction notices from the `PreCompact` hook.
- Checkpoints, at:
  - the `PreCompact` hook;
  - `report_progress` milestones;
  - every `checkpoint_interval_s` (default 300);
  - before any suspension;
  - on completion.
- Interrupts, wall-clock timeouts and suspension.
- Recovery after a container exit or a backend restart.
- Session continuity: SDK `resume` with the per-session `CLAUDE_CONFIG_DIR`.

**Not responsible for:** what work to do, which agent does it, what is permitted (it consumes grants), or the container's security flags (Isolation Manager).

```python
class SessionManager(Protocol):
    async def start(self, spec: SessionSpec) -> SessionHandle: ...
    async def wait(self, session_id: SessionId) -> SessionResult: ...
    async def interrupt(self, session_id: SessionId, reason: str) -> None: ...
    async def checkpoint(self, session_id: SessionId, reason: CheckpointReason) -> CheckpointId: ...
    async def suspend(self, session_id: SessionId, reason: str) -> CheckpointId: ...   # checkpoint, then stop
    async def recover_interrupted(self) -> list[RecoveryOutcome]: ...                  # called at startup
    async def session_view(self, session_id: SessionId) -> SessionView: ...            # query
```

**A checkpoint** records:
- the `runtime_session_ref` (the runtime's own session reference) and transcript position;
- the `snapshot_commit` (via `RepoManager.snapshot`);
- the `progress` the agent reported through the gateway's `report_progress` (completed steps, next step);
- the cumulative cost and turns;
- the reason.

Recovery resumes from the most recent checkpoint. The resume prompt lists the completed steps and the commit, and tells the agent not to redo them, so **completed work is never blindly repeated** ([AGENT_LIFECYCLE.md §6](AGENT_LIFECYCLE.md#6-checkpoints-and-recovery)).

**Events emitted:**
- `session.started`, `session.progress`, `session.checkpointed`
- `session.completed`, `session.failed`, `session.interrupted`, `session.recovered`
- `session.budget_exhausted`, `session.timed_out`

**Events consumed:**
- `resources.pressure.changed`: suspend sessions when the level is `critical`, as instructed by the Resource & Device Manager's suspension list.
- `policy.permission.revoked`: interrupt the affected session.

**Privilege and isolation:**
- Host side: controls containers only through the Isolation Manager and reads their output streams.
- It does not hold the model credential; the gateway does.
- Host sessions run with `tools=[]`, `setting_sources=[]`, and a per-session `CLAUDE_CONFIG_DIR`.

**Failure handling**

| Failure | Detection | Response |
|---|---|---|
| Container crash | Docker `die` event with a non-zero exit and no result line | `interrupted(crashed)`. Retry from the last checkpoint, up to 2 times with backoff (30 s, 120 s). Then `failed` → the Master Agent decides. |
| Out of memory | `OOMKilled=true` | `interrupted(resource_exhausted)`. The Resource & Device Manager is notified. The retry uses the next resource tier, if the policy allows it. Otherwise `failed`. |
| Timeout | wall clock > `timeout_s` | Checkpoint, then stop the container (SIGTERM, a 20 s grace period, then SIGKILL) → `timed_out`. |
| Budget exhausted | gateway HTTP 402 or SDK `error_max_budget_usd` | Checkpoint, then `budget_exhausted` → the Master Agent requests an approval. |
| Provider or network failure | the SDK surfaces API errors; the gateway sees upstream errors | The SDK's own retries run first. Then `interrupted(network)` and a retry with exponential backoff. After 3 consecutive failures, emit an event so the Master Agent pauses the project. |
| Backend restart | at startup | For each `active` session: if its container is still running, **reattach** to the stream (`docker logs --since <last event>`). Otherwise recover from the checkpoint. |
| Transcript missing or corrupt | SDK resume fails | Start a fresh SDK session, seeded with the checkpoint summary and the completed steps. |
| Unauthorized action attempts | `policy.permission.denied` events for the session | Logged. After 5 denials in 10 minutes, interrupt the session and ask for approval. |

**Testing alone:** unit tests use `FakeRuntime` (scripted message streams, injected failures), `FakeIsolationManager` (simulated exits and OOM) and a fake `RepoManager.snapshot`. Integration tests use one real container and a gateway stub.

## 7. Feedback Agent

**Purpose:** decide, with evidence, whether a task's output meets its acceptance criteria.

**Responsibilities**
1. **Deterministic checks.** Tests, lint, type check and build, using the commands from `RepoInspection` and the plan. They run in a **check container** on a throwaway copy of the workspace.
2. **Diff analysis** through Repo Manager queries:
   - size;
   - write-scope compliance;
   - forbidden content, such as likely secrets or large binaries.
3. **Acceptance review.** A model session in a container with the workspace **read-only** and only the `Read`, `Grep` and `Glob` tools. Its output is a structured per-criterion verdict.
4. **Verdict synthesis**, by fixed rules:

   | Condition | Verdict |
   |---|---|
   | A scope violation | `fail` |
   | A required check fails | `needs_changes` |
   | A likely secret in an added line (flag `forbidden_content`) | `needs_changes` |
   | The review rejects any criterion | `needs_changes` |
   | Everything passes | `pass` |
   | The evaluator itself broke | `error` |

   When several hold, the first row wins, except that an evaluator break is `error` whatever else happened.

   - **Forbidden content.** "Likely secret" means only the secret rules in `agentos/core/secret_patterns.py` (`sk-ant-`, private-key headers, `AKIA…`, GitHub and Slack tokens, a `.env` file). The finding names the file and the rule, never the matched text. When it holds, the review is skipped, so the secret never reaches a model or a stored Session. A large binary or a large diff is an informational finding only.
   - **Flags** on the result: `review_unavailable`, `forbidden_content`, `check_unavailable` (an optional check crashed twice), `diff_truncated` (the review saw at most 200 KiB of diff), `flaky` (a failed check passed on its single re-run).
   - **Review outcomes.** Invalid output is retried once, then the verdict comes from the checks alone with `review_unavailable`; an exhausted budget gives the same. A review Session that ends `failed`, `timed_out` or `interrupted`, or a Session Manager error, means the evaluator broke: `error`.

5. **Recording.** Writes the evaluation and stores human feedback.

**Not responsible for:** fixing code, merging, choosing agents, or judging its own infrastructure failures as agent failures.

```python
class FeedbackAgent(Protocol):
    async def evaluate(self, req: EvaluationRequest) -> EvaluationResult: ...
    async def record_human_feedback(self, fb: HumanFeedbackInput) -> None: ...
    async def evaluation_view(self, evaluation_id: EvaluationId) -> EvaluationView: ...   # query
```

**Events emitted:** `feedback.evaluation.started`, `feedback.evaluation.completed`, `feedback.human_feedback.recorded`.
**Events consumed:** none. It is invoked by command.

**Privilege and isolation:**
- Read-only access to the workspace and artifacts. It never holds a write grant.
- Check containers have no egress unless the project's checks need a package registry. Any such registry is a domain that goes into an explicit grant.
- Review sessions have no shell.

**Failure handling**

| Failure | Response |
|---|---|
| Check container crashes or times out | Retry once. If it fails again, the verdict is `error`. This escalates to the user and is **not** counted against the worker. |
| Tests fail, possibly flakily | Re-run only the failed tests once. A failure that persists counts. |
| Review output invalid | Retry once. Then a verdict from the deterministic checks only, flagged `review_unavailable`. |
| Review session budget exhausted | Verdict from checks only, flagged. |

**Testing alone:** verdict synthesis is a pure function with table tests. The check runners are tested against fixture repositories in a container. The review is tested with `FakeRuntime`.

## 8. MultiAgent Manager

**Purpose:** maintain the workforce, and give every task the right worker with the right configuration and capacity.

**Responsibilities**
- **Agent registry:** built-in agents from `agent_templates/`, plus agents installed through the packages service. Versions are immutable.
- **Roster proposal:** maps the plan's roles to installed versions and reports gaps. This is deterministic in v1; no model is used.
- **Recruitment:** creates `agent_instances` for a project.
- **Assignment:**
  - picks an idle instance of the task's role (one task per instance at a time);
  - builds the `ResourceRequest` from the version defaults and the task estimate;
  - asks the Resource & Device Manager for admission. Until M2.8 a fixed-concurrency policy stands in: inside the assignment transaction, under a per-project lock, it compares the number of `working` instances with the project limit and returns `launch` or `queue`.
- **Task context:** comes through a `TaskContextProvider` port, never from the Master Agent's tables (rule 3). `TaskAssignmentContext` carries the project and task ids, the role, the task text and write paths, the task's resource estimate, and `project_max_concurrency` (3 when unset).
- **`WorkerSpec` building:** the system prompt is the version's instructions, plus its skills and workflow, plus the task context. Its tool requests and permission declaration are handed to the policy service for grant composition.
- **Availability** (deferred: not implemented in M2.3): an instance becomes `suspended` (unavailable) after 3 consecutive failed sessions, when its budget is exhausted, or when its version is disabled or uninstalled. Its tasks are reassigned to another instance, or to a newly recruited one if the approved roster allows. Otherwise the task escalates.
- **Performance view:** aggregates evaluations and experience per agent version (read-only queries).

**Not responsible for:** running sessions, deciding permissions (policy does), or scheduling across tasks (the Master Agent does).

```python
class MultiAgentManager(Protocol):
    async def propose_roster(self, plan: PlanDraft) -> RosterProposal: ...
    async def recruit(self, project_id: ProjectId, roster: ApprovedRoster) -> list[AgentInstanceRef]: ...
    async def assign(self, task_id: TaskId) -> Assignment: ...
    async def worker_spec(self, instance_id: AgentInstanceId, task_id: TaskId) -> WorkerSpec: ...
    async def release(self, instance_id: AgentInstanceId) -> None: ...
    async def retire(self, instance_id: AgentInstanceId) -> None: ...
    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> AgentVersionId: ...
    async def workforce_view(self, project_id: ProjectId) -> WorkforceView: ...   # query
```

**Events emitted:**
- `workforce.agent.recruited`, `workforce.agent.assigned`, `workforce.agent.released`, `workforce.agent.retired`
- `workforce.agent.unavailable`, `workforce.task.reassigned`
- `workforce.version.registered`

**Events consumed:** `session.completed`, `session.failed` (availability tracking), and `packages.installation.completed` (registers versions).

**Privilege and isolation:** a host process with no model sessions in v1, no filesystem access, and no containers.

**Failure handling**

| Failure | Response |
|---|---|
| No installed version for a role | Reported as a roster gap at plan approval. The task cannot be approved without one. |
| Admission `reject` | `Assignment(decision=reject, reason=…)`. The Master Agent blocks the task with that reason (for example "needs 6 GiB; container runtime has 7.7 GiB, of which 1.5 GiB is reserved"). |
| Instance crash loop | Marked `suspended`, the task is reassigned, and `workforce.agent.unavailable` is emitted. |
| A version's package is uninstalled during a project | Running sessions finish. New assignments are blocked for that version, and the user is asked to pick a replacement. |

**Testing alone:** registry, roster and assignment logic are unit-tested against a fake Resource & Device Manager and an in-memory store. `WorkerSpec` assembly is tested with golden prompt files.

## 9. Repo Manager

**Purpose:** keep the user's repository safe while giving every task an isolated place to change it, then integrate the results in a controlled way.

**Responsibilities**
- **Inspection:**
  - the repository is valid git;
  - the base branch is clean;
  - languages, package managers, and the test, lint and build commands are detected.
- **Project preparation:** creates `agentos/<slug>/integration` from the base commit.
- **Per-task worktree:** `$AGENTOS_HOME/workspaces/<project_id>/<task_id>/` on branch `agentos/<slug>/task-<short-id>`, created from the integration HEAD.
- **Write scope:**
  - records the task's `write_paths`;
  - answers `overlapping_changes` so the Master Agent can serialise conflicting tasks;
  - verifies after every session that changed files ⊆ `write_paths`.
- **Snapshots:** commits the worktree's changes on the host as "AgentOS (\<role\>) …", with hooks disabled.
- **Diffs and queries** for the Feedback Agent and the UI.
- **Integration:**
  - merges the task branch into the integration branch with `--no-ff`;
  - on a conflict, aborts and reports the files.
- **Final delivery:** merges the integration branch into the user's base branch. This **always** requires approval. The user's recorded checkout must be on the base branch and clean; Delivery only fast-forwards it, and a base branch that is not checked out is not updated.
- **Cleanup:**
  - removes worktrees after integration;
  - keeps task branches until the project is completed or cancelled;
  - `reconcile()` at startup prunes orphans.

**Not responsible for:** running project code (never), deciding what to merge (the Master Agent and the user decide), or pushing to remotes. A push is a v1 non-goal; when added, it will be approval-gated.

```python
class RepoManager(Protocol):
    async def inspect(self, repo_path: Path, base_branch: str) -> RepoInspection: ...
    async def prepare(self, project_id: ProjectId, repo_path: Path, base_branch: str, slug: str) -> RepositoryRef: ...
    async def create_workspace(self, project_id: ProjectId, task_id: TaskId, write_paths: list[str]) -> Workspace: ...
    async def snapshot(self, workspace_id: WorkspaceId, message: str) -> CommitSha | None: ...
    async def verify_scope(self, workspace_id: WorkspaceId) -> ScopeReport: ...         # query
    async def diff(self, workspace_id: WorkspaceId) -> DiffSummary: ...                 # query
    async def overlapping_changes(self, workspace_ids: list[WorkspaceId]) -> list[FileOverlap]: ...  # query
    async def integrate(self, workspace_id: WorkspaceId) -> IntegrationResult: ...
    async def deliver(self, project_id: ProjectId, approval_id: ApprovalId) -> IntegrationResult: ...
    async def remove_workspace(self, workspace_id: WorkspaceId) -> None: ...
    async def reconcile(self) -> ReconcileReport: ...
```

**Events emitted:**
- `repo.repository.prepared`, `repo.repository.delivered`
- `repo.workspace.created`, `repo.workspace.snapshotted`, `repo.workspace.integrated`, `repo.workspace.conflicted`, `repo.workspace.removed`
- Not emitted yet (the M2.4 plan left them out; follow-up): `repo.repository.prepared` and `repo.workspace.created`.
- `repo.scope.violated`

**Events consumed:** none. It is invoked by command, plus the lateral `snapshot` from the Session Manager.

**Privilege and isolation:**
- The only component that runs git against the user's repository. It runs on the host.
- Every git invocation uses `-c core.hooksPath=/dev/null -c core.fsmonitor=false`, so repository-controlled hooks never run on the host.
- It never runs project code or build tools.
- Containers never see `.git`: the Isolation Manager masks it.

**Failure handling**

| Failure | Response |
|---|---|
| The base branch has uncommitted changes | `inspect` reports it, and the project cannot start. AgentOS never stashes or overwrites user work. |
| A git lock (`index.lock`) is held | Retry with backoff (3×). Then fail the operation with the lock path shown. Never delete the lock automatically. |
| Merge conflict | `git merge --abort`. Emit `repo.workspace.conflicted` with the files. The integration branch is unchanged. |
| Scope violation | The snapshot is still made, for evidence. `repo.scope.violated` is emitted, and the Feedback Agent returns `fail`. Nothing is integrated. |
| A worktree directory vanished | `reconcile` recreates it from the task branch at the last snapshot commit. |
| The user moved or rewrote their base branch | Final delivery detects that the base is not an ancestor and asks the user to choose: rebase the integration branch (a new task) or deliver to a new branch. |

**Testing alone:** fully against real git in temporary repositories (fast, deterministic), with no Docker and no model.

## 10. Event catalogue

| Event | Emitter | Payload (summary) |
|---|---|---|
| `master.project.state_changed` | Master Agent | `from`, `to`, `reason` |
| `master.discovery.questions_posted` | Master Agent | `question_ids[]` |
| `master.plan.proposed` / `.decided` | Master Agent | `plan_id`, `version`, `decision` |
| `master.task.state_changed` | Master Agent | `task_id`, `from`, `to`, `reason` |
| `master.task.dispatched` | Master Agent | `task_id`, `session_id`, `agent_instance_id` |
| `master.project.escalated` | Master Agent | `approval_id`, `reason` |
| `session.started` / `.progress` / `.checkpointed` | Session Manager | `session_id`, `role`; progress: `kind`, `summary`, `tokens`, `cost_usd` |
| `session.completed` / `.failed` / `.interrupted` / `.recovered` / `.budget_exhausted` / `.timed_out` | Session Manager | `session_id`, `status`, `reason`, `checkpoint_id` |
| `feedback.evaluation.started` / `.completed` | Feedback Agent | `evaluation_id`, `task_id`; started: `attempt`; completed: `verdict`, `finding_count`, `flags[]` |
| `feedback.human_feedback.recorded` | Feedback Agent | `target`, `rating` |
| `workforce.agent.*`, `workforce.task.reassigned`, `workforce.version.registered` | MultiAgent Manager | `agent_instance_id` / `agent_version_id`, `task_id` |
| `repo.workspace.created` / `.snapshotted` / `.integrated` / `.conflicted` / `.removed` | Repo Manager | `workspace_id`, `branch`, `commit`, `files[]` |
| `repo.repository.delivered` | Repo Manager | `repository_id`, `base_branch`, `commit` |
| `repo.scope.violated` | Repo Manager | `workspace_id`, `paths[]` |
| `packages.installation.completed` | Packages service | `installation_id`, `package_id`, `version`, `digest_sha256` |
| `policy.permission.granted` / `.denied` / `.revoked` / `.expired` | Policy service | `grant_id`, `kind`, `target`, `session_id` |
| `policy.approval.requested` / `.resolved` | Policy service | `approval_id`, `kind`, `decision` |
| `resources.admission.decided` | Resource & Device Manager | `allocation_id`, `decision`, `reason` |
| `resources.pressure.changed` | Resource & Device Manager | `domain` (host / container_runtime / disk), `level`, `suspend[]` |
| `resources.capacity.low` | Resource & Device Manager | `domain`, `available`, `reserve` |
| `isolation.environment.started` / `.exited` | Isolation Manager | `environment_id`, `container_id`, `exit_code`, `oom_killed` |
| `experience.record.created`, `experience.proposal.created` | Experience service | ids |

## 11. Testing the pillars independently

| Fake | Replaces | Used by tests of |
|---|---|---|
| `FakeRuntime` | the Claude Agent SDK adapter: scripted messages, structured outputs, errors, costs | Session Manager, Master Agent prompts, Feedback review |
| `InMemoryEventBus` | event bus + `events` table | all pillars |
| `FakeIsolationManager` | Docker: simulated start, exit, OOM, timeout | Session Manager, Feedback checks |
| `FakeResourceManager` | admission decisions on demand | MultiAgent Manager, Master Agent |
| `FakePolicy` | grants and approvals | Master Agent, Session Manager |
| Fakes of each pillar's Protocol | the other pillars | each pillar |
| Temporary git repositories | the user's repository | Repo Manager (real git, no fake) |
| Isolated compose PostgreSQL | the database | integration tests of every owner's repositories |

A pillar's unit tests need no Docker, no database and no network. Each pillar also has an integration suite that runs against real dependencies.
