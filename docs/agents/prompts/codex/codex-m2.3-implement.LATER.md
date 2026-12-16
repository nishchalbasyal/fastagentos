SEND ONLY AFTER CLAUDE CONFIRMS THAT BRANCH `m2.3-multiagent-manager` AND WORKTREE `agentos-m2.3` EXIST AND THE PLAN IS COMMITTED.

You are implementing AgentOS milestone M2.3 from an approved plan. Your workspace is the git worktree
"/Users/nishchalbasyal/code/agentos-m2.3" on branch `m2.3-multiagent-manager`. The plan is `docs/superpowers/plans/2026-12-16-m2.3-multiagent-manager.md` inside that worktree: it is your requirements.
Binding shared rules: `docs/agents/contract.md` (in your worktree, or `git show main:docs/agents/contract.md`) (read §1–§4 and §7).

Read first, before anything else:
1. GLOSSARY.md at the repo root. Use its words: "Specialist", never "worker", in product text.
2. The spec, docs/superpowers/specs/2026-12-16-first-three-pillars-spec.md: what your Pillar must do. Its Acceptance section lists the Friday demo minimum.
3. Your GitHub issues at https://github.com/nishchalbasyal/fastagentos/issues: #9–#20 (M2.3, Codex). Work them in order; each issue's acceptance criteria are your definition of done. Never create, edit, comment on or close GitHub issues. Report in your task report; the controller closes them.


Before anything else, in a terminal in your worktree, export exactly:
  export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-m23 AGENTOS_TEST_DB_PORT=55442 AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-m23 AGENTOS_VERIFY_DB_PORT=55452
Then do the plan's Step 0 check. Run every test, scripts/check.sh and scripts/verify-foundation.sh only with these set.

How to work, one task at a time, in plan order:
1. Write the task's tests first. Run them; they must fail for the expected reason. Save that output.
2. Implement only what the task says. Run the task's tests (pass), then `bash scripts/check.sh` (exit 0) and, for the
   acceptance task, `bash scripts/verify-foundation.sh` (ALL CHECKS PASSED). Save outputs.
3. Commit on `m2.3-multiagent-manager` only: conventional message ending "(M2.3)", files staged by name.
4. Write a report to "/Users/nishchalbasyal/code/AI System/.superpowers/parallel-dev/reports/codex-M2.3-task-<N>.md":
   files changed, test names, the RED and GREEN results (counts), check.sh result, commit id, anything you were unsure of.

Hard rules:
- Work only inside your worktree. Never edit files in "/Users/nishchalbasyal/code/AI System" except your report files.
- Never open, print or copy any `.env`. Never use or ask for an API key. Never touch the developer database (container
  `agentos-postgres-1`, compose project `agentos`) or another milestone's test stack.
- No push, no merge, no rebase, no amend, no force, no branch other than `m2.3-multiagent-manager`.
- Do not change shared files beyond what the contract allows, do not edit another milestone's code, and do not change the
  plan's interfaces, tables, migration id or event names. If the plan is wrong, unclear, or needs a change in another
  milestone or in `main`: STOP, write the problem in your task report, and tell the owner. Do not improvise.
- If a test fails and you cannot see why after two attempts, stop and report it with the output.
When the final acceptance task is done, reply: "M2.3 done", the list of commits, and the final check.sh and
verify-foundation results.
