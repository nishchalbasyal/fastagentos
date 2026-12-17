# AgentOS — Agent Lifecycle

- **Status:** designed in Phase 1 (2026-12-14). **Not implemented.**
- **Related:** pillar contracts in [CORE_PILLARS.md](CORE_PILLARS.md), isolation in [ISOLATION_ARCHITECTURE.md](ISOLATION_ARCHITECTURE.md), admission in [RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md), tables in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).

## 1. Identity chain

```text
agent            persistent identity          "frontend-developer"             (agents)
 └ agent version  immutable definition          v1.3.0: instructions, skills,   (agent_versions)
                                                 tools, permissions, resources
    └ agent instance  that version on one project  "Frontend Developer #1"        (agent_instances)
       └ session       one run on one task          SDK session + grant +         (sessions)
                                                     container + checkpoints
```

- **Agent:** who it is. Its role, name and history persist across projects.
- **Agent version:** what it knows. It is immutable. Improvements create new versions ([AGENT_EXPERIENCE.md](AGENT_EXPERIENCE.md)), and so do package installs ([AGENT_PACKAGE_SPEC.md](AGENT_PACKAGE_SPEC.md)).
- **Agent instance:** its seat on a project, with the project's budget and roster approval.
- **Session:** one bounded run. It has one grant, one resource allocation and one container at a time (a new container on recovery), and it records checkpoints.

Pillars (Master Agent, Session Manager, Feedback Agent, MultiAgent Manager, Repo Manager) are **not** agents in this chain. They are system code. Their model sessions appear in `sessions` with `role = master | feedback_review | feedback_check`.

## 2. Project lifecycle

Owner: the Master Agent (`ProjectStateMachine`).

```mermaid
stateDiagram-v2
  [*] --> draft: start_project
  draft --> discovery: repository inspected and clean
  discovery --> planning: all questions answered (or user skips)
  planning --> awaiting_plan_approval: plan validated (DAG, roles, criteria, limits)
  awaiting_plan_approval --> planning: user requests changes
  awaiting_plan_approval --> executing: user approves plan + roster + budget
  executing --> paused: user pause / project budget reached / repeated provider failure
  paused --> executing: user resume (and budget approved if needed)
  executing --> planning: re-plan required (conflict escalation, scope change)
  executing --> reviewing: every task done
  reviewing --> completed: delivery merge approved and done
  reviewing --> executing: user requests more work
  draft --> cancelled
  discovery --> cancelled
  planning --> cancelled
  awaiting_plan_approval --> cancelled
  executing --> cancelled: user cancel (sessions checkpointed then stopped)
  paused --> cancelled
  planning --> failed: planning failed after retries and user abandons
  completed --> [*]
  cancelled --> [*]
  failed --> [*]
```

| Transition | Trigger | Guard / effect |
|---|---|---|
| `draft → discovery` | `start_project` | `RepoManager.inspect` reports a git repository with a clean base branch. Otherwise the project stays `draft` with the reason. |
| `planning → awaiting_plan_approval` | `master.plan.proposed` | The plan passes code validation. Roster gaps are shown, and they block approval. |
| `awaiting_plan_approval → executing` | `policy.approval.resolved(approved)` | The plan becomes `approved` (the previous one `superseded`). Instances are recruited and `RepoManager.prepare` creates the integration branch. |
| `executing → paused` | user, budget, or provider failures | No new dispatch. Running sessions are checkpointed and suspended. |
| `executing → reviewing` | the last task becomes `done` | A final-delivery approval is created. |
| `reviewing → completed` | delivery approved | `RepoManager.deliver` merges the integration branch into the user's base branch. |

## 3. Task lifecycle

Owner: the Master Agent. Driven by `tick()` and by events.

```mermaid
stateDiagram-v2
  [*] --> pending: plan approved
  pending --> ready: all dependencies done
  ready --> running: assign → admission launch → workspace → grant → session started
  ready --> blocked: admission reject / no agent for role
  running --> in_review: session completed (final snapshot committed)
  running --> blocked: session failed after retries / budget exhausted / timed out
  running --> ready: suspended under resource pressure (re-queued)
  in_review --> awaiting_approval: verdict pass and policy requires approval to integrate
  in_review --> done: verdict pass, integrated
  in_review --> needs_changes: verdict needs_changes and review_cycles < max
  in_review --> blocked: verdict needs_changes at max cycles / verdict error / merge conflict
  in_review --> failed: verdict fail (scope violation) and user rejects retry
  needs_changes --> ready: findings attached to the next attempt
  awaiting_approval --> done: approved → integrated
  awaiting_approval --> blocked: rejected
  blocked --> ready: user resolves (approval, budget, re-plan, capacity)
  pending --> cancelled
  ready --> cancelled
  blocked --> cancelled
  done --> [*]
  failed --> [*]
  cancelled --> [*]
```

| Transition | Guard / detail |
|---|---|
| `ready → running` | The task's `write_paths` must not overlap any running task's. Admission must be `launch`. All four steps (workspace, grant, session, allocation activation) succeed, or the task stays `ready` and partial resources are released. |
| `running → in_review` | Only after `RepoManager.snapshot` has committed the final state. Evaluation always judges a commit, never a moving directory. |
| `in_review → needs_changes` | `review_cycles += 1`. The next session receives the findings plus the previous checkpoint's progress, on the **same branch**. |
| `in_review → done` | `RepoManager.integrate` succeeded. `repo.workspace.integrated`. Dependants can become `ready`. |
| Merge conflict | `blocked(conflict)`. The next tick re-dispatches once on the new integration HEAD (a new workspace from the integration branch, plus a cherry-pick of the task commits) with the conflict files in the prompt. A second conflict escalates. |
| `blocked` | Always has a `blocked_reason` and, if a human is needed, an `approvals` row. |

## 4. Agent instance lifecycle

Owner: the MultiAgent Manager.

```mermaid
stateDiagram-v2
  [*] --> provisioning: recruit (plan approved)
  provisioning --> idle: instance ready
  idle --> working: assigned to a task (session starting)
  working --> idle: session ended (any outcome) and instance healthy
  working --> suspended: 3 consecutive failed sessions / instance budget exhausted / version disabled
  idle --> suspended: version disabled or uninstalled
  suspended --> idle: user re-enables (or budget raised)
  idle --> retired: project completed / cancelled / user removes
  suspended --> retired
  retired --> [*]
```

A `suspended` instance is **unavailable**. Its pending tasks are reassigned to another instance of the same role, or to a newly recruited one if the approved roster allows; otherwise the task is `blocked` with an approval (`workforce.task.reassigned` / `workforce.agent.unavailable`).

## 5. Session lifecycle

Owner: the Session Manager.

```mermaid
stateDiagram-v2
  [*] --> starting: start(SessionSpec)
  starting --> active: environment verified, stream attached
  starting --> failed: provisioning or verification failed (fail closed)
  active --> completed: final result line, exit 0
  active --> interrupted: container crash / OOM / network failure / backend restart without live container / user interrupt / suspended for pressure
  active --> timed_out: wall clock exceeded (checkpoint first)
  active --> budget_exhausted: gateway 402 or SDK max budget (checkpoint first)
  interrupted --> active: recovered from checkpoint (new container, recovery_count+1)
  interrupted --> failed: retries exhausted
  interrupted --> abandoned: task cancelled / user abandons
  completed --> [*]
  failed --> [*]
  timed_out --> [*]
  budget_exhausted --> [*]
  abandoned --> [*]
```

Every terminal state triggers cleanup: grant revoked, container removed, allocation released ([ISOLATION_ARCHITECTURE.md §8](ISOLATION_ARCHITECTURE.md#8-execution-lifecycle)).

The other lifecycles are documented where they are owned:
- execution grants: [ISOLATION_ARCHITECTURE.md §6](ISOLATION_ARCHITECTURE.md#6-execution-grants);
- resource allocations: [RESOURCE_AND_DEVICE_MANAGEMENT.md §5](RESOURCE_AND_DEVICE_MANAGEMENT.md#5-admission-scheduling);
- approvals: §8 below.

## 6. Checkpoints and recovery

**When a checkpoint is taken:**
- the `PreCompact` hook (context about to be compacted);
- the agent calls `report_progress` (a step finished);
- every `checkpoint_interval_s` (default 300 s) while active;
- before any suspension, timeout stop or budget stop;
- on completion.

**What a checkpoint holds:**
- the SDK session id and transcript position;
- a **snapshot commit** of the worktree, made on the host by the Repo Manager;
- structured progress (`steps_done[]`, `next_step`, `notes`);
- the cumulative cost and turns.

**Recovery procedure** (`SessionManager.recover_interrupted`, run at startup and after a container exit):
1. **Is the container still running?** Containers survive a backend restart. If it is, reattach to its output stream from the last persisted event, and the session continues. Nothing is repeated.
2. Otherwise, load the latest checkpoint. If the worktree has changes newer than the snapshot commit, snapshot them as a `recovery` commit, so partial work is kept and visible to review.
3. Get a **new grant** (fresh token) and a new allocation (admission applies).
4. Start a new container on the same worktree and session directory, passing the checkpoint's `runtime_session_ref` as the request's `resume_ref` (for the Claude Agent SDK, `resume=<session id>`).
5. If the transcript is missing or corrupt, start a fresh SDK session whose prompt contains the checkpoint's `steps_done`, the commits since the base, and `next_step`, with the instruction: *"These steps are complete and committed. Do not redo them; continue from: …"*.
6. `recovery_count += 1`. After 2 failed recoveries, mark the session `failed` and let the Master Agent decide.

Completed work is not blindly repeated because:
- (a) it is committed;
- (b) the progress list is explicit;
- (c) evaluation judges commits, so redone work would simply show up as no diff.

## 7. End-to-end flow

| # | Step | Pillar / service | Output |
|---|---|---|---|
| 1 | The user creates a project (goal, repository, base branch, budget) | API → Master Agent | `projects` row; `RepoManager.inspect` |
| 2 | Discovery: a model session asks clarifying questions | Master Agent (host session, `tools=[]`, schema output) → Session Manager | `discovery_questions` |
| 3 | The user answers | API → Master Agent | answers stored |
| 4 | Planning: a model session drafts a plan | Master Agent → Session Manager | `PlanDraft` |
| 5 | Code validates the plan; the roster is proposed; the budget is estimated | Master Agent, MultiAgent Manager | `project_plans` (proposed), approval request |
| 6 | The user approves plan + roster + budget (+ any non-default permissions per task) | policy service → Master Agent | plan `approved`; instances recruited; integration branch |
| 7 | Scheduling: the ready-set, overlap check, priority order | Master Agent `tick()` | candidates |
| 8 | Assignment and admission | MultiAgent Manager → Resource & Device Manager | `Assignment` (launch / queue / reduce / reject) |
| 9 | Workspace | Repo Manager | worktree + branch, `write_paths` |
| 10 | Grant | policy service | `execution_grants` row, token |
| 11 | Session in a container | Session Manager → Isolation Manager | `sessions`, `execution_environments`, live events |
| 12 | Work: the specialist edits files and runs commands inside its boundary, and calls the model through the gateway | worker container, Agent Gateway | changes, progress, checkpoints |
| 13 | Completion: a final snapshot; cleanup of grant, container and allocation | Session Manager, Repo Manager, policy, Isolation Manager, Resource & Device Manager | commit, `session.completed` |
| 14 | Evaluation: checks + scope + review → verdict | Feedback Agent (check and review containers) | `evaluations` |
| 15 | Integration (with approval if policy requires it) | Master Agent → Repo Manager | merge into the integration branch, or a conflict |
| 16 | Experience recorded | experience service (on `feedback.evaluation.completed`) | `experience_records`; maybe `improvement_proposals` |
| 17 | Repeat 7–16 until every task is done → final delivery approval → merge into the user's branch | Master Agent, Repo Manager | project `completed` |

**Budget exhaustion at any level:**
- **session:** gateway 402 → checkpoint → `budget_exhausted` → task `blocked` + `budget_increase` approval;
- **instance:** the instance is `suspended`;
- **project:** the project is `paused` + approval.

Nothing spends past a limit while waiting.

## 8. Approvals

Owner: the policy service. Requested by any pillar.

```mermaid
stateDiagram-v2
  [*] --> pending: requested (plan, budget, delivery, permission, egress, dependency, device, escalation)
  pending --> approved: user approves
  pending --> rejected: user rejects
  pending --> expired: expires_at passed (default none for plan and delivery; 24 h for in-session requests)
  approved --> [*]
  rejected --> [*]
  expired --> [*]
```

Each approval shows its context and the consequence of each choice (FR-UI-2). Approving a permission never widens a running grant: it issues a new grant, and the session continues from a checkpoint in a new container.

## 9. Design rules

- **Agents never talk to each other directly.** Coordination goes through tasks, artifacts (commits, evaluations) and the Master Agent. There is no agent-to-agent chat.
- **There is no manager per role.** Roles are data, and the MultiAgent Manager handles all of them.
- **No hidden state in model sessions.** Anything a later step depends on is in PostgreSQL or a commit.
- **Every transition has an event.** The UI, audit and recovery rely on it.
- **Pillars do not spawn agents.** They ask the Session Manager, which asks the Isolation Manager.

## 10. Implementation status

All of the above is planned. Phase 2 implements it milestone by milestone ([DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md)).
