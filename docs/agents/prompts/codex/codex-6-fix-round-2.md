READY TO SEND (Codex; the same chat as fix round 1, or a new one). Fix round 2 for #6. One item.

Claude reviewed your commit d8d5794 on `m2.2-lifecycle`. **#5 is accepted**: check.sh 387 passed, all 23 test names
present, and the tests catch a broken terminal guard, a re-running `wait()` and a dropped SDK session id.
**#6 needs one change.** Work in your worktree "/Users/nishchalbasyal/code/agentos-m2.2-lifecycle", on the same branch,
with a NEW commit on top (no amend, no rebase). Use the same exports as before:
  export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-m22b AGENTOS_TEST_DB_PORT=55444 AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-m22b AGENTOS_VERIFY_DB_PORT=55454

## The problem

`SessionManager.recover_interrupted()` in `backend/agentos/pillars/session_manager/manager.py` selects every Session
with status `starting` or `active` and records it as `interrupted` with reason `stale_session`. That includes Sessions
this same manager is still running. Claude confirmed it: start a Session on `FakeRuntime([Hang()])`, wait for
`runtime.hanging`, call `recover_interrupted()` → it returns 1 outcome, the row becomes `interrupted`, and the run keeps
going (the model would keep spending while nothing records it). Issue #6 says recovery is for **stale** Sessions: those
left running by a stopped AgentOS. A Session whose run this manager still holds is not stale.

## What must be true when you finish

1. `recover_interrupted()` skips every Session whose run task this manager holds and that is not done. It still marks
   every other `starting`/`active` Session as `interrupted` (reason `stale_session`, one event each) and leaves finished
   Sessions untouched.
2. New test `test_recover_interrupted_skips_sessions_this_manager_is_running` in
   `tests/integration/test_session_manager.py`: start a Session on `FakeRuntime([Hang()])`, await `runtime.hanging.wait()`,
   call `recover_interrupted()`; assert it returns `[]`, the Session's status is still `starting` or `active`, and no
   `session.interrupted` event exists for it. Then `interrupt()` it so the test cleans up, and assert exactly one
   `session.interrupted` event.
3. Optional, small: drop finished Sessions from `_tasks` and `_states` only if `wait()` still returns the same result
   afterwards (keep the result); skip this if it complicates anything.

## How to work

Write the test first and run it on the current code: it must fail (RED). Fix, then run
`uv run pytest tests/integration/test_session_manager.py -v` and `bash scripts/check.sh` (exit 0) (GREEN). Commit with a
message starting `fix(session-manager):` and ending `(M2.2)`, files staged by name. Do not push. Do not touch GitHub issues.

## Report (reply in this chat; the owner passes it to Claude)

The commit id, the RED and GREEN results for the new test, the check.sh result (passed count), and whether you did item 3.
