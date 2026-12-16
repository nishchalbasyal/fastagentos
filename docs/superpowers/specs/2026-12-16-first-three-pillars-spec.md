# AgentOS Phase 2 — The first three Pillars (spec)

Date: 2026-12-16
Status: ready-for-agent (approved by the owner on 2026-12-16)
Scope: M2.2 Session Manager, M2.3 MultiAgent Manager and M2.4 Repo Manager, each built on its own branch and shown on its own at the 2026-12-18 demo. Words follow [GLOSSARY.md](../../../GLOSSARY.md). The step-by-step implementation plans are separate and are not repeated here: M2.2's is committed on its branch; M2.3's and M2.4's are committed to their branches once revised and checked.

## Problem Statement

AgentOS has its foundation (settings, the database layer, the event log and a health-check server), but none of the five **Pillars** exists yet, so nothing an AI agent does can be shown or trusted:

- No **Session** can run an AI model safely: nothing enforces a **Cost limit**, keeps the user's personal Claude settings out, or keeps secrets out of the records.
- No **Specialist** can join the **Workforce**: nothing installs an **Agent package**, checks it has not been tampered with, or turns it into an **Agent version**.
- No **Task** can safely change the user's repository: nothing gives a Task its own place to work, limits which files it may change, or stops repository content from running code on the user's computer.

The owner must show working software to others on 2026-12-18. The full flow (description → **Plan** → approval → Tasks done by Specialists → reviewed → merged, milestone M2.6) needs two more Pillars that are not planned yet, so it cannot be ready by then.

## Solution

Build three Pillars at the same time, each on its own branch with its own test database and migration number, under one shared set of rules. Each Pillar works and is tested on its own, against fakes of the others. At the demo, each is shown separately:

- **Session Manager:** the owner runs one real AI model call that returns a structured, schema-valid result, with its cost and latency recorded. Every other Session in tests runs against a scripted fake model.
- **MultiAgent Manager:** AgentOS installs the reference frontend-developer Agent package into the Workforce and refuses a tampered copy of it.
- **Repo Manager:** AgentOS gives a Task its own Git worktree, catches a change the Task was not allowed to make, and does not let a repository hook run.
- A short walkthrough of the design, using the glossary.

What each Pillar must do by the demo is listed under Acceptance below, by capability rather than by plan task number, because revising the M2.3 and M2.4 plans splits some of their tasks. A Pillar that is not complete and reviewed by the demo is shown from its own branch; unfinished work is never merged into `main` for the demo. If M2.3 or M2.4 is not merged by the evening of 2026-12-17, the demo falls back to the Session Manager alone.

## User Stories

### Session Manager (M2.2)

1. As the user, I want every **Session** to stop when it reaches its **Cost limit**, so that one model run cannot keep spending past what I allowed.
2. As the **Master Agent**, I want every Session to end in exactly one recorded outcome (completed, failed, timed out, Cost limit reached or too many turns) with its spending recorded, and never a failure reported as success, so that I never act on a broken result and can ask the user before more of the **Project budget** is spent.
3. As the user, I want planning Sessions on my computer to run with no tools and no access to my project files, so that a model call cannot change anything.
4. As the user, I want my personal Claude settings, skills and memory never to load into an AgentOS Session, so that my private configuration never reaches an agent.
5. As the user, I want each Session to get its own empty working folder and its own configuration folder, so that Sessions cannot read each other's transcripts or my repository.
6. As the user, I want no secret (API key, password, token, credential inside a URL) ever stored in the event log, a Session record or a checkpoint, so that my backups never contain credentials.
7. As the user, I want secrets caught even when they are spelled `x-api-key`, `accessToken` or `clientSecret`, appear in the middle of a sentence, or hide inside a URL, so that unusual spellings do not slip through.
8. As the user, I want ordinary counters such as token counts left visible, so that cost reports stay readable.
9. As the user, I want failure reasons stored as fixed codes and error type names, never as raw error messages, so that a secret inside an error message is never saved.
10. As the owner, I want the one real model call to run only when I opt in, in my own terminal with my API key exported for that command alone, so that ordinary test runs cost nothing and no agent ever receives my key.
11. As the owner, I want the model for the real call chosen by a setting, and a clear failure that prints nothing from my environment if I opt in without a key, so that I can pick a cheaper model and a mistake never exposes other variables.
12. As the owner, I want the real call's cost and latency recorded in the status document, so that I can show and plan real costs.
13. As the Master Agent, I want to start a Session and wait for its result, so that I can plan with an AI model.
14. As the user, I want every Session event to name its **Project**, **Task**, **Agent instance** and Session, so that the activity view can show who did what.
15. As the user, I want a Session's state change and its event saved together or not at all, so that the record never disagrees with itself.
16. As the user, I want checkpoints recorded during a Session with increasing sequence numbers, so that progress is not lost.
17. As the user, I want a checkpoint to also save the Task's code changes when the Session has a worktree, so that code and progress are saved together.
18. As the user, I want to interrupt a Session, or suspend it with a checkpoint saved first, so that I can stop work safely.
19. As the user, I want an operation that marks Sessions left running by a stopped AgentOS as "interrupted", so that nothing stays "active" forever. (Calling it at every startup arrives with the full flow, not in this milestone.)
20. As the owner, I want proof that the AI model's SDK can run inside a linux/arm64 container and reach the model through a small proxy on my computer, with no API key inside the container, so that the biggest isolation risk is settled early.
21. As the owner, I want the Session Manager's model connection to be the only code that talks to the Claude Agent SDK, so that the model provider can be faked in tests and changed later.
22. As the owner, I want the SDK version pinned and re-checked on the day it is added, so that an unexpected release cannot change behaviour.

### MultiAgent Manager (M2.3)

23. As the user, I want the reference frontend-developer **Agent package** installed from AgentOS's own templates and recorded as a built-in **Agent version**, so that my **Workforce** has a **Specialist** from the start.
24. As the user, I want any Agent package whose files do not match its recorded checksums refused, so that a tampered Specialist is never installed.
25. As the user, I want packages that contain links pointing outside their folder, or forbidden content, refused, so that a package cannot reach the rest of my computer.
26. As the user, I want AgentOS to check its own copy of a package rather than my folder, and to install that copy with no file allowed to run as a program, so that files changed after the check are never installed.
27. As the user, I want a package description that gives the same setting twice refused, so that a hidden second value cannot replace the one I reviewed.
28. As the user, I want a package that declares an AgentOS version range it does not fit refused, so that a Specialist built for another version is never installed.
29. As the user, I want installation to need my explicit approval and to fail closed without it, so that nothing joins my Workforce by accident.
30. As the user, I want only package folders accepted for now, not archives, so that archive-extraction risks do not exist yet.
31. As the user, I want an Agent version never to change once registered, so that a Specialist behaves the same way every time I use it.
32. As the Master Agent, I want a **Roster** proposal that maps each role in the Plan to an installed Agent version and lists roles with no Specialist, so that the user sees the gaps before approving.
33. As the user, I want the same Plan always to produce the same Roster proposal, so that I can trust what I approve.
34. As the Master Agent, I want Agent instances recruited for an approved Roster, never more per role than the Tasks for that role or the concurrency limit, so that only needed seats are created.
35. As the user, I want each Agent instance to work on one Task at a time and the overall concurrency limit (3 by default) respected even when many Tasks ask at the same moment, so that my computer is not overloaded.
36. As the **Session Manager**, I want a complete description of a Specialist's Session (its instructions, skills, workflow and the Task context), so that every Specialist Session starts from the same, reviewable input.
37. As the owner, I want that description compared with saved expected files in tests, so that any prompt change shows up in review.
38. As the user, I want the packages service never to read my private data, so that installing agents cannot leak project information.

### Repo Manager (M2.4)

39. As the user, I want AgentOS to inspect my repository first and refuse to start from a base branch with uncommitted changes, so that my unsaved work is never mixed in.
40. As the user, I want AgentOS to refuse a path that is not my repository's top folder, a path inside AgentOS's own worktree folder, and a repository in the SHA-256 format it cannot record yet, so that it never works on the wrong repository.
41. As the user, I want a separate integration branch for each Project, so that my own branch is untouched until I approve delivery.
42. As the user, I want each Task to get its own Git worktree, created from the integration branch, so that Tasks cannot interfere with each other or with my checkout.
43. As the user, I want each Task limited to the files and folders it may change, and any change outside them reported, so that a Specialist cannot quietly edit unrelated code.
44. As the user, I want my repository's git hooks and file-monitor programs never to run during AgentOS git operations, so that repository content can never run code on my computer.
45. As the user, I want every AgentOS git command run in a clean environment (none of my shell's git settings, no pager, editor, password prompt or network access) with branch names and paths that can never be read as options, so that a crafted branch or file name cannot make git do something else.
46. As the Session Manager, I want to save a Task's worktree as a commit when a checkpoint is recorded, so that code changes survive a crash.
47. As the **Feedback Agent**, I want the diff of a Task's worktree, so that I can review exactly what changed.
48. As the Master Agent, I want to know which Tasks changed the same files, so that I can order or re-plan conflicting work.
49. As the Master Agent, I want a finished Task merged into the integration branch, and a conflict reported with the integration branch left unchanged, so that one bad merge never corrupts the Project.
50. As the user, I want final delivery into my own branch to happen only after my approval, so that nothing reaches my code without my yes.
51. As the user, I want **Delivery** to check my own checkout first and refuse if it has uncommitted changes or untracked files or is on another branch, to detect conflicts before changing anything, to stop and ask me whenever it cannot guarantee a safe result, and only ever to move my branch forward, so that my work is never silently overwritten.
52. As the user, I want leftover worktrees and branches cleaned up and reconciled after a crash, so that my repository does not fill with abandoned work.
53. As the user, I want AgentOS never to push to any remote, so that nothing leaves my computer without me.

## Implementation Decisions

**Structure and boundaries**
- Each Pillar is its own package among the Pillars; the model connection and its fake live in infrastructure; M2.3 also builds the packages service, which owns installation.
- No Pillar imports another Pillar. Each Pillar publishes its data types and its interface in one public interface module, and other Pillars may use only that.
- Only the Claude model adapter imports the Claude Agent SDK, enforced by the existing import rules. The SDK is pinned to 0.2.195 and re-checked on the day it is added.
- Every on-disk root (Sessions, packages, worktrees) is passed in when a Pillar is created, so tests use temporary folders and never the user's real AgentOS home.

**Session Manager (M2.2)**
- Interface as in CORE_PILLARS §6: start, wait, interrupt, checkpoint, suspend, recover interrupted Sessions, and a read-only Session view.
- The model connection is a streaming interface: a request (prompt, system prompt, model, optional output schema, turn limit, Cost limit, configuration folder, working folder, optional SDK session to resume) produces text pieces, usage updates and one final result whose status is completed, failed, Cost limit reached (internal status `budget_exhausted`, unchanged) or too many turns, with cost, turns and token counts. Interrupting means cancelling the consumer.
- Host Sessions run with no tools, no setting sources, no MCP servers, auto-memory disabled, and a per-Session configuration folder and empty working folder ([ADR 0003](../../decisions/0003-claude-agent-sdk-runtime.md)).
- "Too many turns" from the SDK becomes a failed Session with the reason "max_turns".
- The SDK's Cost limit can overshoot slightly, so the real call records its cost rather than asserting it stayed under the limit.
- Credentials come only from the process environment, never from `.env`, settings or command arguments. Until the Agent Gateway exists (M2.7), host Sessions use the API key directly in the AgentOS process; this deviation from [SECURITY.md](../../SECURITY.md) §5 is recorded in the status document.
- Every Session event carries the Project, Task, Agent instance and Session ids, with the actor "session_manager". Terminal events carry exactly: session id, role, status, reason, checkpoint id, cost and turns.
- Recovery in M2.2 is an operation that only marks stale starting or active Sessions as interrupted. Nothing calls it at startup yet, and resuming from a checkpoint is M2.10.
- The secret redaction fix (D1) is the first task, before any credential enters the process.

**MultiAgent Manager and the packages service (M2.3)**
- MultiAgent Manager interface as in CORE_PILLARS §8: propose Roster, recruit, assign, build the Specialist's Session description, release, retire, register an Agent version, and a Workforce view. It has no file access.
- The packages service installs packages. It accepts package folders only, copies the package into its own staging area and checks that copy (checksums, links, forbidden content, duplicate settings, a declared version range it can satisfy), installs it read-only with no file allowed to run as a program, and needs approval through a local fail-closed approval port until the policy service exists (M2.7).
- When an installation completes, the MultiAgent Manager has the packages service re-check the installed copy's checksum, then registers the Agent version.
- The reference package is installed by the packages service from AgentOS's own templates and recorded as built-in, with the slug `frontend-developer` (owner decision, 2026-12-15).
- Roster: one Agent version per role (the latest active one; ties broken by id), recruiting at most the smaller of "Tasks for that role" and the concurrency limit.
- Admission goes through the Resource & Device Manager's admission interface, implemented for now by a fixed-concurrency policy (default 3); M2.8 replaces it behind the same interface. The limit holds under simultaneous requests, which is proven against the real database.
- The Specialist Session description names a model tier (fast, default or deep); a Session names a concrete model; the mapping between them is M2.6's.
- The assignment context includes the Project's concurrency limit, so the MultiAgent Manager never reads the Master Agent's tables.
- Availability tracking (suspending an Agent instance after repeated failures) is deferred.

**Repo Manager (M2.4)**
- Interface as in CORE_PILLARS §9, with two additions: preparing a Project takes its slug, and creating a worktree takes the Project id.
- Inspection refuses a path that is not the repository's top folder, a path inside AgentOS's worktree folder, a base branch with uncommitted changes, and SHA-256 repositories.
- The set of files a Task may change is a list of exact files or folder prefixes, with no wildcards.
- A **Worktree** separates a Task's changes, not its permissions: it is not a security boundary. What a Task can access stays with its Session's execution environment and AgentOS's permission controls (M2.7); the Repo Manager does not replace them.
- Every git call runs with hooks and file monitors off, in an environment built from scratch (no inherited Git variables, no pager, editor, password prompt or network protocol), with branch names and paths passed so they cannot be read as options, and with branch names and Project slugs checked first.
- The system git configuration is ignored and the user's global configuration is kept, so Git LFS works. Accepted risk (owner decision, 2026-12-15): programs that the user's global configuration runs during checkout and add, such as LFS filters, still run.
- Integration uses a merge commit; a conflict leaves the integration branch unchanged.
- Final delivery always needs approval, checked through a local fail-closed approval port. Before changing anything, it inspects the user's checkout again and refuses unless the checkout is on the base branch with no uncommitted changes and no untracked files (ignored files aside). It detects conflicts first: if the base branch has moved so that the Integration branch no longer follows it, it changes nothing and reports that a decision is required. Whenever it cannot guarantee a safe result, it stops and asks the user; it never silently overwrites the user's work. Otherwise it only moves the base branch forward. It emits a new "repository delivered" event, never the per-Task "integrated" event.
- Delivery and reconciliation are built last.

**Between the Pillars**
- The one cross-Pillar call in this spec: the Session Manager asks the Repo Manager to snapshot a worktree, by worktree id and message, getting back a commit id or nothing. Both sides use exactly this shape with plain types, so M2.6 can connect the real Repo Manager.

**Schema**
- Session Manager: Sessions and checkpoints (migration 0002). MultiAgent Manager: agents, Agent versions, agent skills and Agent instances (0003). Repo Manager: its repository and worktree tables (0004).
- Each migration branches from the M2.1 migration on its own branch; at integration they are chained in merge order, and one link migration (0005) adds the foreign keys between the three. M2.5 starts at 0006.
- References to tables owned by another or a later milestone are nullable ids without foreign keys until then. ADR 0013, written in M2.2, lists every such deferred link and when it is added.

## Testing Decisions

**What makes a good test here:** it checks behaviour a caller can observe through a Pillar's public interface (returned results, saved rows, emitted events, git state), not internal helpers. Tests are written first. Each test needs only its own Pillar.

**Seams (all already agreed in the shared rules; no new ones):**
1. **Each Pillar's public interface.** This is the highest seam and where nearly all tests sit, against real PostgreSQL (isolated per milestone) and, for the Repo Manager, real git in temporary repositories.
2. **The model connection.** The only fake in Session Manager tests is the scripted fake model; the real model is reached only in the one opt-in test the owner runs.
3. **The snapshot call between the Session Manager and the Repo Manager.** Each side tests its half against a fake of the other, with the exact agreed shape.

**What is tested, per Pillar**
- Session Manager: redaction (including what is stored and replayed); host Session options; every outcome (completed, failed, Cost limit reached, timed out, too many turns); state and event saved together; event identity and terminal content; no secret in Session rows or checkpoints; checkpoint order and uniqueness; interrupt, suspend and stale-Session recovery; its migration's shape, ancestry and downgrade; the opt-in real call (owner only).
- MultiAgent Manager and packages service: installing the reference package; refusing tampered, linked and forbidden packages, duplicate settings and an unmet version range; a source folder changed after staging does not change what is installed, and installed files cannot run as programs; approval required; Roster gaps; one Task per Agent instance; the concurrency limit under simultaneous requests against the real database; the Specialist Session description against saved expected files; the packages service never reading private tables.
- Repo Manager: one shared hostile-repository fixture that tries every way repository content could run code (hooks, file monitors and similar), none of which may run; inherited Git variables, option-like branch names, special path syntax, and paths with spaces or newlines; a dirty base branch, a wrong path and a SHA-256 repository are refused; worktree creation; a change outside the allowed files is detected; diffs and overlapping changes; a conflict leaves the integration branch unchanged; delivery is refused without approval, refused with uncommitted changes or an untracked file in the user's checkout (files unchanged byte for byte), and changes nothing and asks for a decision when the base branch has moved.

**Prior art in the repository:** the event-log integration tests (real PostgreSQL in an isolated, per-run database); the migration tests (upgrade, downgrade, ancestry and the full model-versus-migration comparison); the import-rule tests; the secret-leak tests for the command line; and the test-database guard tests added for parallel work. Each milestone keeps all checks and the foundation verification green with its own test database names and ports.

## Acceptance

### Friday demo, 2026-12-18 (shown from the Pillar's own branch if it is not merged)

**Session Manager**
- [ ] Secret redaction, the Sessions and checkpoints schema, the model interface with its fake, and the Claude adapter with tool-free host options are done.
- [ ] Every outcome works against the fake model; checkpoints, interrupt, suspend and stale-Session marking work.
- [ ] The owner's opt-in real call passes, and its cost and latency are recorded.
- [ ] All checks pass on the branch.

**MultiAgent Manager**
- [ ] The package checks (checksums, links, forbidden content, duplicate settings, version range) and the Agent schema are done.
- [ ] Approval-gated installation from a staged copy works.
- [ ] The reference package installs, and a tampered copy is refused.
- [ ] All checks pass on the branch.

**Repo Manager**
- [ ] The hardened git boundary and the repository schema are done.
- [ ] Inspection and preparation work, and a dirty base branch is refused.
- [ ] A Task gets its own worktree, and snapshots work.
- [ ] A change outside the allowed files is detected, and the hostile repository's hook does not run.
- [ ] All checks pass on the branch.

**The demo as a whole**
- [ ] The three Pillars are shown separately, with the glossary walkthrough.
- [ ] If M2.3 or M2.4 is not merged by the evening of 2026-12-17, the Session Manager is shown alone.

### Full milestone (needed before merging into `main`)

**Session Manager:** everything for the demo, plus:
- [ ] The status section records the real-call result and the deviation from SECURITY.md §5.
- [ ] The foundation verification passes and the whole branch is reviewed.
- [ ] The owner has run the SDK-in-container probe (this may land after the merge).

**MultiAgent Manager:** everything for the demo, plus:
- [ ] The Roster proposal with gaps, recruitment, and assignment under the concurrency limit (proven under simultaneous requests) work.
- [ ] The Specialist Session description matches its saved expected files.
- [ ] The packages service never reads private data.
- [ ] The status section is written and the branch is reviewed; it merges after M2.2.

**Repo Manager:** everything for the demo, plus:
- [ ] Diffs and overlapping changes work.
- [ ] Integration works, and a conflict leaves the integration branch unchanged.
- [ ] Delivery is approval-gated and safe for the user's checkout: it refuses uncommitted or untracked changes, detects conflicts before changing anything, stops and asks when safety cannot be guaranteed, and never silently overwrites the user's work.
- [ ] Worktree removal and reconciliation work.
- [ ] The status section is written and the branch is reviewed; it merges last.

**After all three are merged**
- [ ] The migrations are chained in merge order, and the 0005 link migration is added.
- [ ] The exact table-list migration test is restored.
- [ ] CORE_PILLARS signatures and events are updated.
- [ ] The import rule between Pillar interfaces is added.
- [ ] The dependency lock file is merged once.
- [ ] All checks and the foundation verification pass on `main`.

## Out of Scope

- The Feedback Agent (M2.5), the Master Agent and the full end-to-end flow (M2.6).
- Feedback Agent review Sessions: they are M2.5's work, run through this Session Manager on the fake model until container Sessions arrive in M2.7.
- Calling stale-Session recovery at every AgentOS startup, and resuming from checkpoints (M2.10).
- The isolation plane, the Agent Gateway, container Sessions and execution grants (M2.7); only the opt-in SDK-in-container probe is included.
- The full Resource & Device Manager (M2.8); only the fixed-concurrency admission policy is included.
- The API and web UI (M2.9), private experience and memory (M2.11), and more Specialists (M2.12).
- AgentOS Hub, package archives, pushing to remotes, wildcard file scopes and Agent instance availability tracking.
- The three minor findings from the review of the parallel setup commit (leading-zero ports, extra verify-script tests, the dev-port check): fixed after the demo.

## Further Notes

- **How the three Pillars are built** (from the shared rules; not user-facing requirements):
  - Each Pillar is built on its own branch and worktree, with its own test database names, ports and migration number. Each is tested against fakes of the others.
  - Shared files change only in agreed ways: append-only sections, and no edits to shared test setup.
  - Every plan names exact tasks, test names and expected results, so a developer agent can build without asking questions.
  - Every branch keeps all checks and the foundation verification passing.
  - Only complete, reviewed Pillars are merged into `main`, in the order Session Manager → MultiAgent Manager → Repo Manager.
- **Who builds what:** Claude subagents build M2.2, because it is the first code to hold a model credential. Codex/ChatGPT builds M2.3 and Copilot builds M2.4. The owner runs the real-model test and the container probe personally; no agent ever receives the API key.
- **Plans:** M2.2's plan is committed on `m2.2-session-manager`. As of 2026-12-16, M2.3's and M2.4's drafts are still being revised against their fix lists; each is committed to its branch once the controller has checked it. The shared rules for the three branches are kept locally (git-ignored) with the coordination plan.
- **Tracker:** no issue tracker is configured, so this spec lives in the repository's spec folder. To publish it as issues later, run the skills' tracker setup and sign in to GitHub. The repository is public, so issues there are public too.
