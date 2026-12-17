# Blueprint: know the repo, then do any task

For every coding agent that works here, whichever tool it is (Claude, Codex, Copilot, OpenCode or a new one), and for the owner.

**No issue belongs to a worker.** The owner gives you a task such as `M2.6`, or one issue number, and a job: **build** or **review**. Any worker can get any of them, and can take over one that another worker started. A worker's name in a folder, an old prompt or a branch says who did it before, not who must do it.

1. New to this repo, or a fresh chat: [Know the repo](#know-the-repo).
2. Given a task: find its issues in [Tasks](#tasks), then [Do a task](#do-a-task).
3. Given one issue: [Do an issue](#do-an-issue).
4. Reviewing: [Review](#review).

## Tasks

A task is a group of related issues, listed in the order to build them. **W** means the Windows laptop, **O** means the owner runs it.

| Task | What | Issues | Needs first |
|---|---|---|---|
| **M2.2** | Session Manager | #1-8, #30 | – |
| **M2.3** | MultiAgent Manager | #9-20, #31 | – |
| **M2.4** | Repo Manager | #21-29, #32 | – |
| **M2.5** | Feedback Agent | #33-43 | M2.2, M2.3, M2.4 |
| **PRE** | Docker readiness | #61 | – |
| **M2.5.1** | Runtime and provider seam | #57, #59, #60, #58 | M2.5 |
| **M2.6** | Master Agent, then all five Pillars together | #62-66 | M2.5.1 |
| **M2.6s** | Starter Specialists and skills | #67 | M2.5.1 |
| **M2.7** | Containers, gateway, first real Specialist | #68-71, #72 (O), #73 (W, O) | PRE, M2.5.1; #72 and #73 also M2.6; #73 also WIN |
| **M2.8** | Resources and devices | #74, #75 (W), #76, #77 | PRE; #75 also WIN |
| **M2.9** | API and web app | #78-85, #86 (W) | #78 and #79 nothing; #80-83 M2.6; #84 M2.8; #85 M2.7; #86 WIN |
| **M2.9b** | Desktop app | #87-91, #92 (W), #93, #94 | #87 only PRE; the rest M2.6, M2.7, M2.9; #92 also WIN |
| **WIN** | Windows support | #49 (W), #50 (W), #51 (W), #48, #52 (W), #53 (W), #54 (W), #55 (W) | – |
| **BETA** | Final acceptance runs | #95 (O), #96 (W, O) | everything above |

M2.1 was finished before issues existed. M2.7b and M2.10–M2.13 are in `docs/DEVELOPMENT_ROADMAP.md` and have no issues yet. #56 (the Beta spec) and #47 (Windows) are trackers, not work.

**Status is live on GitHub**, so this table has none:
```bash
python3 scripts/tasks.py          # every task
python3 scripts/tasks.py M2.6     # one task, issue by issue
```

| Status | Meaning | Who sets it |
|---|---|---|
| `ready` | nothing blocks it, nobody has it | automatic |
| `waits for #n` | blocker #n is still open | automatic |
| `in progress` | a worker has it | you, when you start |
| `in review` | built, waiting for a review or the merge | you, when you report |
| `done` | closed | the merge |

**The worker who has an issue keeps its status right:**
```bash
gh issue edit <n> --add-label "in progress" && gh issue comment <n> --body "Started by <your name> on branch <branch>."
gh issue edit <n> --remove-label "in progress" --add-label "in review"    # when you report
gh issue edit <n> --remove-label "in review" --add-label "in progress"    # when a review says FIX
gh issue edit <n> --remove-label "in progress"                            # when you stop without finishing
```
If your sandbox cannot reach GitHub, put these commands in your report for the owner. When an issue is created, the controller adds it to the table; the script names every open issue that is in no task.

## Know the repo

AgentOS is a local-first desktop product: the user states a goal, and a team of AI agents plans and builds it in the user's git repository. This repo is the product's Python backend, its documents and its example agent packages.

**Two meanings of "agent".** In the product, an Agent is something AgentOS runs. In `AGENTS.md` and this folder, it is you. `GLOSSARY.md` has the product's words; code, tests and docs use them.

### Where things are

| Path | What is there |
|---|---|
| `backend/agentos/core/` | settings, ids (UUIDv7), clock, errors, secret patterns |
| `backend/agentos/pillars/` | the five Pillars, one folder each. Start with a Pillar's `interface.py`: its public types and protocol |
| `backend/agentos/services/packages/` | validates and installs Agent packages; `capabilities.py` is the allowed capability list |
| `backend/agentos/infrastructure/` | `runtime/` (AI model calls, with `fake.py` for tests), `events/` (the event bus), `storage/postgres/` (all tables in `models.py`), `isolation/` (Docker), `checks/` (the check-runner port) |
| `backend/agentos/api/`, `cli.py` | the local API and the `agentos serve` / `agentos doctor` commands |
| `database/migrations/versions/` | Alembic migrations, one numbered chain |
| `agent_templates/` | example Agent packages (YAML and Markdown, no code) |
| `tests/unit/`, `tests/integration/` | mirror the backend; `integration` needs Docker |
| `docs/` | design documents; `docs/README.md` says which to read when |
| `docs/decisions/` | ADRs: why things are the way they are. Binding |

A folder named in a design document but missing from `backend/` is not built yet. `docs/CORE_PILLARS.md` and `docs/SYSTEM_ARCHITECTURE.md` describe the target. For what exists today, trust the code and `git log origin/main`, then the milestone sections from "M2.2 Session Manager" onward in `docs/IMPLEMENTATION_STATUS.md`; §1 of that file describes M2.1 only.

### How the parts work together

The Master Agent plans a Project and commands the other Pillars. The MultiAgent Manager picks a Specialist for each Task, the Repo Manager gives the Task its own git worktree, the Session Manager runs the model Session, and the Feedback Agent judges the result. Pillars report back by publishing events. They are built and tested separately; issue #66 is the first to join all five.

### Rules the code relies on

- **Models propose, code decides** (ADR 0004): model output is validated by code before it changes any state.
- **Imports point down:** `api` → `pillars` → `services` / `infrastructure` → `core`. A Pillar imports another Pillar only through its `interface.py`. `uv run lint-imports` enforces this; a new Pillar is added to its contracts in `pyproject.toml`.
- **One owner per table:** only the owning Pillar or service writes it (`docs/CORE_PILLARS.md` §3).
- **State and event are saved together:** record events inside `EventBus.transaction()`, in the same transaction as the state change.
- **Every model call goes through the Session Manager.** Only `infrastructure/runtime/claude/` imports the Claude SDK, and only `infrastructure/isolation/` talks to Docker.
- **Migrations are never edited once merged.** Take the next free number, after checking `origin/main` **and** unmerged branches. A new table also goes into `models.py`, `docs/DATABASE_SCHEMA.md` and the exact table list in `tests/integration/test_migrations.py`; if your issue's allowed files leave that test out, name it in your report.
- **Tests use fakes** (`FakeRuntime`, in-memory stores), never a real model. `scripts/check.sh` is the one check that counts.

### You know the repo when

You can answer these for your issue, each with a file path. Find out what you cannot answer before you write code; read the area your issue touches, not the whole repo.

1. Which Pillar, service or infrastructure folder owns this behaviour, and what does its interface promise?
2. Who calls it, and what does it call?
3. Which tables and events does it use?
4. Which ADR limits how it may be built?
5. Which existing test is the closest model for yours?

## Where task information lives

| Where | What | Always there? |
|---|---|---|
| The GitHub issue | what to build, acceptance criteria, allowed files, branch name, blockers | yes |
| [`prompts/issues/<n>.md`](prompts/README.md) | extra notes for issue `<n>`: known traps, decisions, a fix round | no, only when there is something to add |
| [`prompts/codex/`](prompts/README.md), `prompts/copilot/` | prompts sent before 17 December 2026, kept as history | – |
| [`HISTORY.md`](HISTORY.md) | log of what was accepted, and why | – |
| [`issue-tracker.md`](issue-tracker.md), [`domain.md`](domain.md) | `gh` commands; how to use the glossary and ADRs | – |
| [`contract.md`](contract.md), [`master-plan.md`](master-plan.md) | rules and plan of the finished M2.2–M2.5 work | – |

No notes file means the issue is enough: start.

**When they disagree:** the issue decides what to build and which files you may change. This page decides how to work: checks, review, pushing, closing. A notes file adds to the issue and wins over it only where it says so.

## Do a task

1. **See where it stands:** `python3 scripts/tasks.py <task>`. Skip issues that are done. Leave an issue that another worker has `in progress` unless the owner told you to take it over.
2. **Choose your issues:** in table order, those your computer can do (W, O) and whose blockers are either merged or earlier in this same task. If none is left, report why and stop.
3. **Use one branch and one worktree for the whole task:** `task/<task>` in `../agentos-<task>`, for example `task/m2.6` in `../agentos-m2.6`. This replaces the branch names in the issues. If an issue of the task already has a branch with work on it, start the task branch from that one instead of `origin/main`. The test database ports use the number of the first issue you build.
4. **Do each issue in turn** with [Do an issue](#do-an-issue): its own status, tests, commits ending `(#<n>)` and criteria, with `scripts/check.sh` exit 0 before the next one starts. Stay inside the allowed files of the issue you are on. If one fails its stop rule, stop the task there; later issues depend on it.
5. **Report once** for the task: the [report format](#report-format) with one part per issue, then the issues you left and why.

The task is finished when every issue you chose is merged and closed, `python3 scripts/tasks.py <task>` shows that, and the documents are updated. A big task can be split: the owner names the issues ("M2.9, only #78 and #79").

## Do an issue

1. **Read** the issue (`gh issue view <n>`) and its comments (`gh issue view <n> --comments`), `docs/agents/prompts/issues/<n>.md` if it exists, and the files its Agent brief lists. Check that the issue's "Machine" line fits the computer you are on.
2. **Check that it can start.** Every blocker must be closed **and** its PR merged into `origin/main`; a closed issue alone does not prove that. Blockers you built earlier on the same task branch count as merged. If one is missing, report it and stop.
3. **Set the status** to `in progress` ([how](#tasks)).
4. **Open the worktree.** In a task, use the task's worktree. Otherwise the branch belongs to the issue, and its name is in the issue.
   - `git worktree list` or `git branch -a` already shows it: someone started. Continue there, see [Taking over](#taking-over-an-issue).
   - Otherwise, from any checkout of the repo:
     ```bash
     git fetch origin
     git worktree add ../agentos-<n> -b <branch> origin/main
     cd ../agentos-<n>
     uv sync --locked
     ```
5. **Set your test database** in every shell that runs tests. The ports are 56000 + issue and 57000 + issue, for example for #58:
   ```bash
   export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-58 AGENTOS_TEST_DB_PORT=56058
   export AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-58 AGENTOS_VERIFY_DB_PORT=57058
   ```
6. **Answer the five questions** in [You know the repo when](#you-know-the-repo-when).
7. **Write a failing test for each acceptance criterion**, and keep the failing output for your report.
8. **Implement** until those tests pass, then try the feature with real and bad input (see [What reviews caught](#what-reviews-caught)).
9. **Commit** in small steps, files staged by name, messages ending `(#<n>)`. `bash scripts/check.sh tests/unit` exits 0 before each commit.
10. **Update the documents** the issue lists, and add one short entry to `docs/IMPLEMENTATION_STATUS.md` if the issue allows that file.
11. **Rebase and run the full check:** `git fetch origin && git rebase origin/main && bash scripts/check.sh`. It must exit 0 **with the integration tests included**.
12. **Report** in chat, using the [report format](#report-format). Set the status to `in review`.

An issue without code, such as an audit or a document, skips steps 5 and 7 and proves each criterion with the command or file it asks for.

**Stop and report** when the same test still fails after two attempts, when you need a file outside the allowed list, or when the issue, an ADR and the code disagree.

**If your sandbox blocks something:**
- creating the worktree: ask the owner to run step 4 in a normal terminal;
- uv: use `export UV_CACHE_DIR="$PWD/.venv/uv-cache" UV_OFFLINE=1`;
- the database: report "full check not run"; the owner runs step 11 and pastes you the result.

**If the integration tests all fail with `password authentication failed`:** an interrupted run left an old test database. Run the check once more; the failed run has already removed it.

### Taking over an issue

One worker at a time works on an issue. The owner decides when it changes hands.

1. Read `git status`, `git log origin/main..HEAD`, `git diff origin/main...HEAD` and the previous worker's report, if the owner gives you one.
2. Keep uncommitted work: finish it and commit it, or ask the owner before you remove any of it.
3. Run the tests yourself, and compare the code with every acceptance criterion. What the previous worker said is done counts only after you have checked it.
4. Continue at the first step of [Do an issue](#do-an-issue) that is not finished. Name the previous worker in your report: you are both authors now.

## Review

Any worker who wrote none of the commits can review an issue or a whole task, in a fresh chat. For a task, check every issue on the branch and give one answer that names each.

1. In the issue's worktree, read `git diff origin/main...HEAD` against every acceptance criterion, the allowed files and the issue's notes file.
2. Run the full `bash scripts/check.sh` yourself, with that issue's database settings. The author's result does not count.
3. Run the feature with real and bad input, beyond the author's tests.
4. Check the records: every document in the issue's "When finished, update" list matches the code, and `python3 scripts/tasks.py <task>` shows each reviewed issue `in review`. A missing or wrong one is a FIX.
5. Answer **ACCEPTED** with the commit id and the check's last line, or **FIX** with a numbered list: the problem, how to reproduce it, the expected result. The owner gives the list to the author or to another worker; fixes are new commits, and you review again.

### What reviews caught

All of these passed the author's unit tests:
- a pattern that also matched ordinary words (`sk-` inside `task-…`);
- empty, blank and duplicate values that were accepted;
- a timeout too short for a slow first call, hidden by a fake;
- an exception on malformed output from another program;
- an optional dependency that made the whole health check fail.

## Pushing, merging and closing

| Step | Who | When |
|---|---|---|
| Add the `HISTORY.md` entry | the worker who has the task | the reviewer wrote ACCEPTED |
| Push the branch and open the PR | owner | the entry is committed |
| Merge the PR | owner | the PR is accepted and up to date with `main` |
| Finish: issues closed, comments, status | the worker who has the task | the PR is merged |

**The log entry.** After ACCEPTED, add one entry at the end of `docs/agents/HISTORY.md` and commit it on the same branch: the date and task, the issues, the accepted commit, the check's last line, who built and who reviewed, and anything decided or left open. Every issue allows this file. The commit changes nothing else, so it needs no new review. If a rebase conflicts there, keep both entries.

**Closing.** The PR description has one line `Closes #<n>` for each issue whose criteria are all met and checked by the reviewer, so the merge closes it. An issue with a criterion still open, such as an owner-run check, gets `Part of #<n>` and stays open. No issue is closed before its review says ACCEPTED and its PR is merged.

**Finishing.** When the owner says the PR is merged, for each issue:
```bash
gh issue view <n> --json state --jq .state       # CLOSED; if not: gh issue close <n> --reason completed
gh issue edit <n> --remove-label "in review"
gh issue comment <n> --body "Reviewed by <reviewer> at <commit>. scripts/check.sh: <last line>. Not verified: <list or none>. Merged in PR #<pr>."
```
Then run `python3 scripts/tasks.py <task>` and report its output with the tasks that are now ready.

The repository is public: keep keys, `.env` contents and personal data out of issues and PRs.

## Report format

1. Issue, branch, commit ids, your name, and earlier authors if you took over
2. Files changed
3. Failing result before, passing result after
4. Last line and exit code of the full `scripts/check.sh`, or "full check not run" and why
5. Each acceptance criterion: met, or why not
6. What you tried by hand with real and bad input
7. PR title and description, with a `Closes #<n>` or `Part of #<n>` line for each issue
8. Open questions, and anything the next worker should know

## For the owner

See what is ready: `python3 scripts/tasks.py`. Open the worker you want in the repo and send one of these. `<work>` is a task (`task M2.6`) or an issue (`issue #58`).

> **Build:** You are `<worker>`. Read `AGENTS.md` and `docs/agents/BLUEPRINT.md`, then build `<work>`.

> **Take over:** You are `<worker>`. Read `AGENTS.md` and `docs/agents/BLUEPRINT.md`, then take over `<work>` from `<previous worker>`. Their last report: `<paste it, or "none">`

> **Review:** You are `<worker>`. Read `AGENTS.md` and `docs/agents/BLUEPRINT.md`, then review `<work>`. The author's report: `<paste it>`

> **Accepted:** The review of `<work>` says ACCEPTED: `<paste it>`. Add the log entry as `docs/agents/BLUEPRINT.md` says, then tell me it is ready to push.

> **Finish:** The PR for `<work>` is merged: #`<pr>`. Finish it as `docs/agents/BLUEPRINT.md` says.

Two tasks can run at the same time when neither blocks the other and their allowed files do not overlap. Keep every report for the reviewer and for Claude.
