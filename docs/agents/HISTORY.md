# AgentOS work log

## 2026-12-16: Claude session (M2.2 #1–#3, worker coordination)

### Done and verified
- **#1 redaction, #2 sessions/checkpoints schema + ADR 0013, #3 model interface + fake model**: on branch `m2.2-session-manager` (folder `~/code/agentos-m2.2`). Commits cc7a4a0, 0505e6f and fe5fb84, plus review fixes 6bbb606, 3ccd6b0, 5da43b0 and 20cdb98. `scripts/check.sh` exit 0 with 364 tests. A two-axis review (standards, spec) ran, and its leak findings were fixed. **Not pushed.** GitHub #1–#3 are closed with verification comments.

### Worker status at the end of the session
| Worker | Work | Branch / folder | State |
|---|---|---|---|
| Codex | #5, #6 Session lifecycle + checkpoints | `m2.2-lifecycle` / `~/code/agentos-m2.2-lifecycle` (4cf2e28, 0991e43) | **Reviewed by Claude: NOT accepted yet.** See the findings below. Do not merge. |
| Copilot | #4, #8 Claude adapter + container probe | `m2.2-claude-adapter` / `~/code/agentos-m2.2-adapter` (6319769 at last look) | In progress. Needs Claude's security review before merging. |
| Copilot | #21 M2.4 plan | draft in `AI System/.superpowers/plan-drafts/2026-12-16-m2.4-repo-manager.md` | Checked by Claude. Send `copilot-1b-fix-and-commit-m2.4-plan-issue-21.md` to apply corrections A–I and commit the plan to `m2.4-repo-manager`. #21 stays open until that commit exists. |
| Codex | #9 M2.3 plan | — | Not started (prompt `codex-1-…`). |

### Codex #5/#6 review findings (2026-12-16; to turn into a fix prompt next session)
1. **Placeholder tests.** `tests/unit/pillars/session_manager/test_lifecycle.py` and `test_checkpoints.py` use the plan's test names but assert nothing real (`assert tmp_path.name`). Delete them or make them real. "374 passed" overstates what is verified.
2. **`wait()` runs the model on every call.** A second `wait`, or a `wait` after `interrupt`, runs and spends again. `start()` should launch the run and `wait()` should only await it. A Session this manager is not running must raise an error.
3. **`_spec_from_row` invents a spec** (empty prompt, `timeout_s=1`) and `wait()` can run the model with it. Never run from an invented spec; build event identity from the row instead.
4. **Two terminal events on interrupt.** `interrupt()` records `session.interrupted`, and the cancelled `wait()` records it again. A second `interrupt` also records another. The rule is exactly one recorded outcome.
5. **The SDK session id from the result is dropped.** `wait()` writes `row.sdk_session_id = spec_row.sdk_session_id`, the old value.
6. Terminal `checkpoint_id` is always `None`, even after `suspend`, which made a checkpoint.
7. The constructor takes duplicate aliases (`event_bus`/`bus`, `sessions_root`/`root`). Keep one signature.
8. `transcript_ref` is `sessions/<id>/…`, not relative to the Session folder. Checkpoint with an unknown reason → a raw database error, not an explicit error.
9. Missing plan tests:
   - max turns → failed with reason `max_turns`;
   - the Session view writes nothing;
   - state and event roll back together on an injected failure;
   - no secret in `progress`;
   - latest checkpoint / sequence unique per Session;
   - recovery leaves completed Sessions untouched;
   - interrupt and suspend assert their outcomes.

### Decisions made this session
- Prompts for the owner go in this folder (`~/code/agentos-prompts/`), never in hidden `.superpowers/`.
- Workers create their own branches (from 20cdb98 for M2.2).
- Shared folder rule: the Session Manager builds `cwd = <root>/sessions/<session_id>` and `config_dir = cwd/claude`, and the Claude adapter checks and creates them.
- M2.4 rulings:
  - task branches are kept until M2.6; `reconcile` deletes orphan task branches only when they are already merged into the Integration branch;
  - inspection's language and command detection is deferred out of M2.4.
- The old M2.4 draft (2026-12-15) was lost; Copilot rebuilt the plan from the fix list.

## 2026-12-16: agent instructions and prompts moved into the repo

- Prompts, the contract, the master plan and this log were scattered across five places outside git (`AI System/prompts/`, `~/code/agentos-prompts/` and three `.superpowers/` folders), so workers in other worktrees could not see them.
- They now live in `docs/agents/`: `contract.md`, `master-plan.md`, `HISTORY.md`, and `prompts/{codex,copilot}/` with `prompts/README.md` as the index. Root `AGENTS.md` and `.github/copilot-instructions.md` point here; `CLAUDE.md` tells Claude to write new prompts here.
- Copies were verified with SHA-256. Only the contract path inside three prompts and `master-plan.md` changed. Sent, superseded and duplicate prompts went to `AI System/.superpowers/archive/2026-12-16/` (local); nothing was deleted.
- The earlier coordination plan (git-ref claims, `docs/development/agent-workflow/`) is superseded by this smaller cleanup and archived with the rest.

## 2026-12-16: M2.2 worker fixes accepted and merged

- Codex fix rounds d8d5794 and 2eca27f (#5, #6) and Copilot fix round 514df6f + 5eaf5f1 (#4, #8) reviewed by Claude in separate review checkouts: check.sh passes on each, and deliberately breaking each fix fails its tests (A4's chmod is the one fix no test guards on its own; the folder is still created 0700).
- Merged into `m2.2-session-manager` (3d3cc19, not pushed): check.sh 405 passed, 1 skipped (owner-only real call); verify-foundation all passed. #5 and #6 closed with verification comments.
- Open for the demo: the owner's real call (#4) with cost and latency recorded. Open for the full milestone: the probe (#8) and #7 (status section, SECURITY.md §5 deviation, whole-branch review).

## 2026-12-16: #7 Session Manager ready to merge (pending the owner's real call)

- Status section `## M2.2 Session Manager` written in `docs/IMPLEMENTATION_STATUS.md`. The real call and the probe are recorded as "not run yet".
- Whole-branch review by two fresh reviewers (standards, spec). All Task 6 checks passed. Fixed with failing tests first (990cc7d):
  - Sessions become `active`;
  - started and checkpointed events carry `session_id` and `role`;
  - `turns` is an int;
  - resume is rejected until M2.10;
  - the package root exports only the interface;
  - no `jsonschema` import;
  - probe gate and missing-Docker tests.
- Recorded in the plan (538e307): the integration-only test layout and the executor split. The plan's checkboxes are now current. Refactors deferred until after the demo.
- `m2.2-session-manager` = 538e307: `check.sh` 410 passed, 1 skipped; `verify-foundation` passed. Not pushed.
- #7 stays open only because #4 blocks it: the owner's real call, with its cost and latency recorded.

## 2026-12-16: owner real call passed; #4 and #7 closed

- Owner ran the opt-in real call: PASSED, cost_usd=0.005953, latency_ms=7510 (claude-opus-5-5, SDK 0.2.195). Recorded in `docs/IMPLEMENTATION_STATUS.md` on `m2.2-session-manager` (678e086, not pushed).
- #4 and #7 closed with verification comments. M2.2 demo minimum reached. Open: #8 probe (owner, may follow the merge) and #30 merge into `main` (owner approval).

## 2026-12-16: #8 probe passed; M2.2 complete

- Owner probe PASSED: stream_chunks=22, latency_ms=2108, stream_gap_ms=965.719. Two probe bugs fixed before it (5d68c7b newline, 7beaa69 closed stdin + measurement guard). #8 closed.
- `m2.2-session-manager` = 1515396 (pushed). Staged #30 merge on `agent-docs` = merge of it (412 passed, verify-foundation passed); owner fast-forwards `main`, then #30 closes.

## 2026-12-16: #30 closed; M2.2 on main

- Owner fast-forwarded `main` to 96ba03c. On it: check.sh 412 passed, 1 skipped; verify-foundation passed. #30 closed. `origin/main` still 1338ea6 (owner pushes).

## 2026-12-16: M2.4 plan accepted (#21 closed); M2.3 plan reviewed

- Copilot committed the M2.4 plan on `m2.4-repo-manager` (9fd127d); corrections A–I verified, links clean, ticket order matches. #21 closed. #22 and #23 startable.
- Codex applied M2.3 fixes 1–20 to the draft. Review: 1–6 and 8–19 hold; gaps in fixes 7, 14, 20 plus header/base/test-name/headings. Prompt `codex/codex-9-fix-commit-m2.3-plan.md` (A–H, then commit) ready to send.

## 2026-12-16: M2.3 plan accepted (#9 closed)

- Codex committed the M2.3 plan on `m2.3-multiagent-manager` (5b18648); corrections A–H verified, links clean, ticket order matches. #9 closed. #10 and #13 startable. Both build prompts (M2.3, M2.4) ready to send.

## 2026-12-16: M2.3 built and accepted (#10–#20 closed)

- `m2.3-multiagent-manager` = f84554f (13 worker commits + controller status note; not pushed). check.sh 406 passed, verify-foundation passed on review ports; 58/60 plan test names (2 covered); 4 mutation checks all caught. #17 ruling: pure decide_admission called inside the locked transaction until M2.8. Next: #31 merge into main (owner approval; re-chain 0003 → 0002).

## 2026-12-16: M2.4 built and accepted (#22–#29 closed)

- `m2.4-repo-manager` = 41929f5 (not pushed). check.sh 397 passed, verify-foundation passed on review ports; 46/47 plan test names (CAS test removed by ruling); mutation checks: hooks 31 failed, fsmonitor 33, dirty delivery 2, both on-base checks 1. Worker accidentally ran uv in `AI System`: venv now matches main lock (dry-run: no changes). Next: #31 and #32 merges (owner approval).

## 2026-12-16: M2.3 and M2.4 integrated (#31, #32)

- On `agent-docs`: b8126e2 merge M2.3, c1fb23c re-chain 0003→0002, f383815 merge M2.4, 4cba25a re-chain 0004→0003, 678b631 link revision 0005 (sessions → agent_instances, workspaces; SET NULL), 4b44e5d exact table test, Pillar interface import contract, CORE_PILLARS updates, tests adjusted for the new keys.
- check.sh 548 passed, 1 skipped; 4 import contracts kept; verify-foundation passed.
- Known gap: Repo Manager does not emit `repo.repository.prepared` / `repo.workspace.created` (not in the M2.4 plan).
- Waiting: owner fast-forwards `main` and pushes; then #31 and #32 close.

## 2026-12-16 — M2.5 Feedback Agent planned and approved

- #31 and #32 closed after the owner pushed `main` (c1ee95e).
- Design and plan written (e46921c), verified against `main`: migration `0006` after `0005`; no FK on `evaluations.task_id` (ADR 0013, M2.6). A context-free reviewer read the design; its questions were settled as "Controller calls" in the design.
- Owner approved the design and plan with the proposed answers: `EvaluationRequest` gains `project_id`, `agent_version_id`, `evaluated_commit`; a secret in the diff is `needs_changes` (shared `core/secret_patterns.py`). Worker not yet chosen.
- Issues #33–#42 (Tasks 1–10) and #43 (merge into `main`) created. Approval committed (41a3e82).
- Branch `m2.5-feedback-agent` and worktree `../agentos-m2.5` created at 41a3e82. Contract row M2.5: `agentos-test-m25`/55444, `agentos-verify-m25`/55454.
- Prompt ready: `docs/agents/prompts/m2.5-feedback-agent-implement.md`.

## 2026-12-17: #59, #60, #61 accepted; workers cover for Claude until 20 December

- #59 = 21f49c5 (658 passed), #60 = e323bd9 (650 passed), #61 = 1eebd1f (659 passed), each with 1 skipped. Pushed; PRs #99, #100, #101 open. Issues closed at the owner's request before the merges.
- #61: the Windows hand check is still outstanding (owner).
- #62 = 22f1d4b: full check 774 passed, 2 skipped. Not independently reviewed, not pushed.
- Known gap: packages without a default workflow install but cannot run a Task (`worker_spec`); assigned to #64.
- OpenCode joins as a worker. `BLUEPRINT.md` holds the plan for 17–19 December; the reviewing worker closes issues in that time.

## 2026-12-17: any worker can take any issue

- Owner decision: work is assigned by issue number, and no issue belongs to a worker. `BLUEPRINT.md` is now permanent: a tour of the codebase, then how to build, take over and review any issue. `AGENTS.md` sends every new agent there first.
- The 17–19 December plan table, with its fixed workers, is removed. Blockers on GitHub give the order; the task notes moved to `prompts/issues/<number>.md`.
- `BLUEPRINT.md` also lists every task (M2.2 … BETA) with its issues, and `scripts/tasks.py` shows their live status. The owner can assign a whole task; its worker keeps the status, works on one branch, and finishes the issues after the merge.
- The merge closes issues (`Closes #n`), which replaces "the reviewer closes". Unchanged: an independent review first, and the owner pushes and merges.

## 2026-12-17: #58 Runtime capabilities accepted (M2.5.1)

- #58 = a55a4dd on `task/m2.5.1`. First round at ff63460 was FIX (sort order, provider check, blank provider names); fixed in a55a4dd. Built by OpenCode, reviewed by Claude. `scripts/check.sh`: 712 passed, 1 skipped, 39 warnings in 73.54s (0:01:13).
- Not verified: the opt-in real-model test.

## 2026-12-25: M2.6 (#62–#66) and M2.6s (#67) accepted

- #67 = 5f90b72 on `task/m2.6s`, built by OpenCode, reviewed by Claude: ACCEPTED (716 passed, 1 skipped). The recruiter criterion was checked by hand against #64's ranking: each package is picked for its own capabilities.
- #62–#66 on `task/m2.6`, built by Claude (#62) and OpenCode (#63–#66), reviewed by Claude at ac4dcdf: FIX. Three findings: concurrent `tick()` could dispatch a Task twice and overwrite an `on_event` block; a failed recruitment or repository preparation after approval left the Project stuck in `executing`; review findings never reached the next attempt.
- Fixed by Claude in fef228e and 9e5bf5e (migration `0011`), at the owner's request because no other worker was available. **The fixes were not reviewed independently.**
- Merged for one PR as 44e31c9. `scripts/check.sh` on that tree: 911 passed, 2 skipped, 39 warnings in 82.30s (0:01:22).
- Owner accepted changes outside the allowed files: `repo_manager/manager.py` and its test (#66), `tests/integration/test_migrations.py` (#62, #63).
- Not verified: the opt-in real-model tests. #62 was not reviewed by a worker other than Claude.
- Left open: discovery and planning Session costs are not counted in `spent_usd`; `tick()` waits for each Session in turn (revisit for M2.7); a Worktree created before a failed Session start stays active; ADR 0013 cross-owner Task links stay deferred.
