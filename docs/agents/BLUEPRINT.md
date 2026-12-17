# Blueprint: know the repo, then do any issue

For every coding agent that works here, whichever tool it is (Claude, Codex, Copilot, OpenCode or a new one), and for the owner.

**No issue belongs to a worker.** The owner gives you an issue number and a job: **build** or **review**. Any worker can get any issue, and can take over one that another worker started. A worker's name in a folder, an old prompt or a branch says who did it before, not who must do it.

1. New to this repo, or a fresh chat: [Know the repo](#know-the-repo).
2. Building: [Do an issue](#do-an-issue). Reviewing: [Review an issue](#review-an-issue).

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

## Do an issue

1. **Read** the issue (`gh issue view <n>`) and its comments (`gh issue view <n> --comments`), `docs/agents/prompts/issues/<n>.md` if it exists, and the files its Agent brief lists. Check that the issue's "Machine" line fits the computer you are on.
2. **Check that it can start.** Every blocker must be closed **and** its PR merged into `origin/main`; a closed issue alone does not prove that. If one is missing, report it and stop.
3. **Open the worktree.** The branch belongs to the issue, and its name is in the issue.
   - `git worktree list` or `git branch -a` already shows it: someone started. Continue there, see [Taking over](#taking-over-an-issue).
   - Otherwise, from any checkout of the repo:
     ```bash
     git fetch origin
     git worktree add ../agentos-<n> -b <branch> origin/main
     cd ../agentos-<n>
     uv sync --locked
     ```
4. **Set your test database** in every shell that runs tests. The ports are 56000 + issue and 57000 + issue, for example for #58:
   ```bash
   export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-58 AGENTOS_TEST_DB_PORT=56058
   export AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-58 AGENTOS_VERIFY_DB_PORT=57058
   ```
5. **Answer the five questions** in [You know the repo when](#you-know-the-repo-when).
6. **Write a failing test for each acceptance criterion**, and keep the failing output for your report.
7. **Implement** until those tests pass, then try the feature with real and bad input (see [What reviews caught](#what-reviews-caught)).
8. **Commit** in small steps, files staged by name, messages ending `(#<n>)`. `bash scripts/check.sh tests/unit` exits 0 before each commit.
9. **Update the documents** the issue lists, and add one short entry to `docs/IMPLEMENTATION_STATUS.md` if the issue allows that file.
10. **Rebase and run the full check:** `git fetch origin && git rebase origin/main && bash scripts/check.sh`. It must exit 0 **with the integration tests included**.
11. **Report** in chat, using the [report format](#report-format).

An issue without code, such as an audit or a document, skips steps 4 and 6 and proves each criterion with the command or file it asks for.

**Stop and report** when the same test still fails after two attempts, when you need a file outside the allowed list, or when the issue, an ADR and the code disagree.

**If your sandbox blocks something:**
- creating the worktree: ask the owner to run step 3 in a normal terminal;
- uv: use `export UV_CACHE_DIR="$PWD/.venv/uv-cache" UV_OFFLINE=1`;
- the database: report "full check not run"; the owner runs step 10 and pastes you the result.

**If the integration tests all fail with `password authentication failed`:** an interrupted run left an old test database. Run the check once more; the failed run has already removed it.

### Taking over an issue

One worker at a time works on an issue. The owner decides when it changes hands.

1. Read `git status`, `git log origin/main..HEAD`, `git diff origin/main...HEAD` and the previous worker's report, if the owner gives you one.
2. Keep uncommitted work: finish it and commit it, or ask the owner before you remove any of it.
3. Run the tests yourself, and compare the code with every acceptance criterion. What the previous worker said is done counts only after you have checked it.
4. Continue at the first step of [Do an issue](#do-an-issue) that is not finished. Name the previous worker in your report: you are both authors now.

## Review an issue

Any worker who wrote none of the issue's commits can review it, in a fresh chat.

1. In the issue's worktree, read `git diff origin/main...HEAD` against every acceptance criterion, the allowed files and the issue's notes file.
2. Run the full `bash scripts/check.sh` yourself, with that issue's database settings. The author's result does not count.
3. Run the feature with real and bad input, beyond the author's tests.
4. Answer **ACCEPTED** with the commit id and the check's last line, or **FIX** with a numbered list: the problem, how to reproduce it, the expected result. The owner gives the list to the author or to another worker; fixes are new commits, and you review again.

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
| Push the branch and open the PR | owner | the reviewer wrote ACCEPTED |
| Merge the PR | owner | the PR is accepted and up to date with `main` |
| Comment on and close the issue | until 19 December 2026 the reviewer; after that Claude, or whoever the owner names | the PR is merged |

Closing needs all four: every acceptance criterion checked, the full check run by the reviewer with exit 0, ACCEPTED, and the PR merged. An author never closes their own issue. The comment states the commit, the check result and anything not verified:
```bash
gh issue comment <n> --body "Reviewed at <commit>. scripts/check.sh: <last line>. Not verified: <list or none>. Merged in PR #<pr>."
gh issue close <n> --reason completed
```
The repository is public: keep keys, `.env` contents and personal data out of issues and PRs.

## Report format

1. Issue, branch, commit ids, your name, and earlier authors if you took over
2. Files changed
3. Failing result before, passing result after
4. Last line and exit code of the full `scripts/check.sh`, or "full check not run" and why
5. Each acceptance criterion: met, or why not
6. What you tried by hand with real and bad input
7. PR title and description, starting with `Closes #<n>`
8. Open questions, and anything the next worker should know

## For the owner

See which issues have no open blocker:
```bash
gh issue list --state open --limit 200 --json number,title,blockedBy --jq '.[] | select(([.blockedBy.nodes[] | select(.state == "OPEN")] | length) == 0) | "#\(.number) \(.title)"'
```

Open the worker you want in the repo and send one of these:

> **Build:** You are `<worker>`. Read `AGENTS.md` and `docs/agents/BLUEPRINT.md`, then build issue #`<n>`.

> **Take over:** You are `<worker>`. Read `AGENTS.md` and `docs/agents/BLUEPRINT.md`, then take over issue #`<n>` from `<previous worker>`. Their last report: `<paste it, or "none">`

> **Review:** You are `<worker>`. Read `AGENTS.md` and `docs/agents/BLUEPRINT.md`, then review issue #`<n>`. The author's report: `<paste it>`

Two issues can run at the same time when neither blocks the other and their allowed files do not overlap. Keep every report for the reviewer and for Claude.
