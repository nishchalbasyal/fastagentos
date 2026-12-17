# Blueprint: 17–19 December 2026, while Claude is away

For OpenCode, Codex, Copilot and the owner. Claude, the usual controller, is back on 20 December. Until then the workers build **and** review each other's work, and this page replaces Claude's prompts.

**Worker, start here:** find your name in [The plan](#the-plan), take your first row that is not finished, and follow [How to do a task](#how-to-do-a-task).

## State on 17 December

| Issue | State | What is left |
|---|---|---|
| #57 Neutral runtime contract | merged | nothing |
| #59 Package format v1alpha2 | reviewed, issue closed, PR #99 open | owner merges |
| #60 OpenAI key redaction | reviewed, issue closed, PR #100 open | owner merges |
| #61 Docker readiness | reviewed, issue closed, PR #101 open | owner does the Windows check, then merges |
| #62 Master Agent discovery | built, full check passed (774), **not independently reviewed, not pushed** | Codex reviews it (row 1) |

A closed issue does not mean the code is on `main`. A task can start when the PRs in its "Needs merged" column show `MERGED` in `gh pr list --state all`.

## The plan

| Row | Day | Worker | Task | Branch | Needs merged | Reviewer |
|---|---|---|---|---|---|---|
| 1 | 1 | Codex | Review and finish #62 ([notes](#62)) | `m26/06-master-agent-discovery` | #99, #100, #101 | Codex |
| 2 | 1 | OpenCode | Build #58 Runtime capabilities ([notes](#58)) | `m251/02-runtime-capabilities` | nothing | Codex |
| 3 | 1–2 | Copilot | Build #78 API foundation ([notes](#78)) | `m29/22-api-foundation` | #101 | OpenCode |
| 4 | 2 | OpenCode | Build #67 Starter Specialists ([notes](#67)) | `m26s/11-starter-specialists` | #99 | Copilot |
| 5 | 2–3 | Codex | Build #63 Planning ([notes](#63)) | `m26/07-planning-with-validation` | the #62 PR, #99 | OpenCode |
| 6 | 3 | Codex | Build #64 Recruitment ([notes](#64)), only if #63 is merged | `m26/08-capability-recruitment` | the #63 PR | OpenCode |

A review request comes before your next build row. If your next row is still waiting for a merge, say so in your report and stop there. When your rows are finished, you are done: every other issue (#65, #66, #68, #74, #87, the Windows track) waits for Claude.

## How to do a task

1. **Read** `AGENTS.md`, the issue (`gh issue view <n>`), the files its Agent brief lists, and this page's notes for it. The issue's acceptance criteria and allowed files are binding.
2. **Open the worktree.** If `git worktree list` already shows the branch, continue there: `git log origin/main..HEAD` and `git status` show what is done. Otherwise, from any checkout of the repo, with `<n>` the issue number:
   ```bash
   git fetch origin
   git worktree add ../agentos-<n> -b <branch> origin/main
   cd ../agentos-<n>
   uv sync --locked
   ```
3. **Set your test database** in every shell that runs tests. The ports are 56000 + issue and 57000 + issue, for example for #58:
   ```bash
   export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-58 AGENTOS_TEST_DB_PORT=56058
   export AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-58 AGENTOS_VERIFY_DB_PORT=57058
   ```
4. **Write a failing test for each acceptance criterion**, and keep the failing output for your report.
5. **Implement** until those tests pass, then try the feature with real and bad input (see [What reviews caught](#what-reviews-caught)).
6. **Commit** in small steps, files staged by name, messages ending `(#<n>)`. `bash scripts/check.sh tests/unit` exits 0 before each commit.
7. **Update** `docs/IMPLEMENTATION_STATUS.md` with one short entry.
8. **Rebase and run the full check:** `git fetch origin && git rebase origin/main && bash scripts/check.sh`. It must exit 0 **with the integration tests included**.
9. **Report** in chat, using the [report format](#report-format).

**If your sandbox blocks something:** for uv, use `export UV_CACHE_DIR="$PWD/.venv/uv-cache" UV_OFFLINE=1`. If the database is unreachable, report "full check not run"; the owner runs step 8 in a normal terminal and pastes you the result.

**If the integration tests all fail with `password authentication failed`:** an interrupted run left an old test database. Run the check once more; the failed run has already removed it.

**Stop and report** when the same test still fails after two attempts, when you need a file outside the allowed list, or when the issue, an ADR and the code disagree.

## How to review

The reviewer is a different worker from the author, in a fresh chat. For #62 the author was Claude, so Codex may review it.

1. In the author's worktree, read `git diff origin/main...HEAD` against every acceptance criterion and the allowed files.
2. Run the full `bash scripts/check.sh` yourself, with that issue's database settings. The author's result does not count.
3. Run the feature with real and bad input, beyond the author's tests.
4. Answer **ACCEPTED** with the commit id and the check's last line, or **FIX** with a numbered list: the problem, how to reproduce it, the expected result. The author fixes in new commits and you review again.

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
| Comment on and close the issue | the reviewer | the PR is merged |

For these three days the **reviewer** stands in for Claude on closing issues. Authors never close their own. Closing needs all four: every acceptance criterion checked, the full check run by the reviewer with exit 0, ACCEPTED, and the PR merged. The comment states the commit, the check result and anything not verified:
```bash
gh issue comment <n> --body "Reviewed at <commit>. scripts/check.sh: <last line>. Not verified: <list or none>. Merged in PR #<pr>."
gh issue close <n> --reason completed
```
The repository is public: keep keys, `.env` contents and personal data out of issues and PRs.

## Task notes

These add to the issue; they do not replace it.

### #62
- Claude built it. The worktree is already there: `git worktree list` shows it on `m26/06-master-agent-discovery`. Its database settings use 56062 and 57062.
- Review first. Then rebase onto `main` after #99, #100 and #101 are merged. `docs/IMPLEMENTATION_STATUS.md` will conflict with #60: keep both entries. Run the full check again after the rebase.
- If you had to change code beyond that conflict, OpenCode reviews your change.
- The real-model test `test_real_discovery.py` is skipped by default. The owner decides whether to run it.

### #58
- No migration and no dependency.
- The refusal must happen before the runtime is called. Prove it with a fake that fails the test if it is started.

### #78
- Build on the `/api/health` from #101: its status depends on the database only.
- The token must not appear in logs, events or error responses. Test a missing, wrong and correct token, for REST and for the WebSocket.
- Test that no event is lost or repeated when replay switches to live.

### #67
- Copy the shape of `agent_templates/frontend-developer-v1alpha2/`, with `agentos/package/v1alpha2` in every YAML document.
- Use only tags from `backend/agentos/services/packages/capabilities.py`. If one is missing, name it in your report.
- Give every package a `workflows.default`. The format makes it optional, but `worker_spec` in `multi_agent_manager/manager.py` still fails without one.
- List every file in the manifest, then regenerate `CHECKSUMS`, sorted by path. A test validates and installs every folder in `agent_templates/`.
- The criterion about the recruiter cannot be checked before #64. Write "not verified, covered by #64" in the closing comment.

### #63
- #62 uses migration `0008`, so yours is `0009`.
- Use `FakeRuntime`. Table-test a cycle, a Task depending on itself, an unknown dependency, an over-budget estimate and a forbidden write path.

### #64
- If you need a migration, it is the next number after #63's.
- Also remove the gap named under #67: a package without a default workflow must be able to run a Task. Add a test with `frontend-developer-v1alpha2`.
- Check that each #67 package is picked for a Task that needs its capabilities.

## Report format

1. Issue, branch and commit ids
2. Files changed
3. Failing result before, passing result after
4. Last line and exit code of the full `scripts/check.sh`, or "full check not run" and why
5. Each acceptance criterion: met, or why not
6. What you tried by hand with real and bad input
7. PR title and description, starting with `Closes #<n>`
8. Open questions, and the next row of the plan

## Owner checklist

| Day | Do |
|---|---|
| 1 | Merge #99 and #100. Run the Windows check for #61 (`uv run agentos doctor`: Docker Desktop quit → `not running`, exit 1; Linux containers → `ready`, exit 0; Windows containers → `Windows-containers mode`, exit 1), then merge #101. Start Codex on row 1, OpenCode on row 2, then Copilot on row 3. |
| 2 | Pass finished work to its reviewer. Push, open and merge what was accepted. Start rows 4 and 5. |
| 3 | The same. Start row 6 only if #63 is merged. Keep every report for Claude. |

To start a worker, open it in the repo and send:
> You are `<OpenCode | Codex | Copilot>`. Read `AGENTS.md`, then `docs/agents/BLUEPRINT.md`. Do row `<number>` of the plan and report in the format given there.

To start a review, send:
> You are `<name>`, reviewing issue #`<n>`. Read `AGENTS.md`, then follow "How to review" in `docs/agents/BLUEPRINT.md`. The author's report: `<paste it>`
