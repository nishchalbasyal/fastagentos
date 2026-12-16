READY TO SEND (Codex; the same chat as #5/#6 or a new one). Fix round 1 for #5/#6.

Claude reviewed your commits 4cf2e28 and 0991e43 on `m2.2-lifecycle`. They are NOT accepted yet. The structure is good
(interface, events, the snapshot port, the shared folder rule); the problems below are in run ownership, terminal outcomes
and tests. Fix them on the same branch, in your worktree "/Users/nishchalbasyal/code/agentos-m2.2-lifecycle", with NEW
commits on top (no amend, no rebase).

Before anything else, in a terminal in your worktree, export exactly (same stack as before):
  export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-m22b AGENTOS_TEST_DB_PORT=55444 AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-m22b AGENTOS_VERIFY_DB_PORT=55454
Run every test and check.sh only with these set.

Read again: the plan `docs/superpowers/plans/2026-12-16-m2.2-session-manager.md` Tasks 5a and 5b (every test name and
what it must prove), and your issues #5 and #6 (acceptance criteria = definition of done). `docs/DATABASE_SCHEMA.md:329`
for `transcript_ref`.

## What must be true when you finish

1. **One run per Session.** `start()` saves the row and `session.started` (one transaction, as now), then launches the run
   as an asyncio task that the manager keeps. `wait()` only awaits that task (shielded, so a cancelled caller does not stop
   the run) and returns its `SessionResult`. A second `wait()` returns the same result and runs nothing:
   `len(runtime.requests) == 1`. `wait()` on a Session this manager did not start raises `AgentOSError`.
2. **The model runs only from the `SessionSpec` given to `start()`.** Delete `_spec_from_row`. Events for `interrupt`,
   `checkpoint`, `suspend` and `recover_interrupted` take their identity (project_id, task_id, agent_instance_id, role)
   from the stored row. `RuntimeRequest.resume_sdk_session_id` stays `None` (no resume until M2.10).
3. **Exactly one recorded outcome per Session.** One guarded writer records every terminal outcome: in one EventBus
   transaction it loads the row with `with_for_update=True` and writes the terminal status and its event only while the
   status is `starting` or `active`; otherwise it writes nothing. `interrupt()` records `interrupted` with the caller's
   reason FIRST, then cancels the run; the cancelled run then records nothing. A second `interrupt()`, or an `interrupt()`
   after the Session ended, records nothing. `wait()` after `interrupt()` returns `status="interrupted"` and does not raise.
4. **The SDK session id from this run is stored**: `sessions.sdk_session_id` = the `sdk_session_id` of the run's
   `RuntimeResult` (today manager.py line 159 writes back the old value).
5. **Terminal `checkpoint_id`**: the terminal event and the `SessionResult` carry the Session's latest checkpoint id, or
   `None` when it has none. After `suspend()`, it equals the id `suspend()` returned.
6. **One constructor signature**: `SessionManager(runtime, session_factory, event_bus, sessions_root, snapshotter=None)`,
   all required except `snapshotter`. Remove the `bus` and `root` aliases.
7. **`transcript_ref` is relative to the Session folder**: `"transcript.jsonl"` (DATABASE_SCHEMA:329), not
   `sessions/<id>/...`.
8. **Explicit errors**: `checkpoint()` with a reason outside `CheckpointReason` raises `AgentOSError` before any database
   write; `checkpoint()`, `interrupt()` and `suspend()` on an unknown Session raise `AgentOSError`.
9. **Every test is real.** Your unit files `tests/unit/pillars/session_manager/test_lifecycle.py` and
   `test_checkpoints.py` assert nothing (`assert tmp_path.name`); delete both. Because the manager talks to SQLAlchemy
   directly, put ALL Session Manager tests in `tests/integration/test_session_manager.py` (test database + `FakeRuntime`,
   your local `session_factory` fixture). This replaces the plan's "fake event bus" unit tests; the test names stay the
   plan's. Split your combined tests so each plan name exists once.

## Tests: these 23 names, each asserting what it says

From the plan (Task 5a): `test_start_and_wait_complete_and_emit_events`, `test_runtime_failure_persists_failed_status`,
`test_max_turns_is_failed_with_reason`, `test_budget_exhaustion_persists_distinct_status`,
`test_timeout_persists_timed_out`, `test_session_view_is_read_only`, `test_session_state_and_event_commit_atomically`
(an injected failure inside the transaction leaves neither the state change nor the event),
`test_session_started_completed_events_use_session_identity`, `test_failure_reason_never_contains_secret`.

From the plan (Task 5b): `test_checkpoint_persists_progress_and_increments_sequence` (also asserts
`transcript_ref == "transcript.jsonl"`), `test_checkpoint_calls_snapshotter_only_with_workspace`,
`test_checkpoint_rejects_unknown_reason_and_missing_session`, `test_progress_never_contains_secret`,
`test_interrupt_and_suspend` (asserts the `interrupted` status, the reason, and after suspend the terminal
`checkpoint_id` == the suspend checkpoint id), `test_checkpoint_round_trip_and_latest_order`,
`test_latest_checkpoint_query_returns_greatest_seq`, `test_checkpoint_sequence_unique_per_session`,
`test_recover_interrupted_marks_stale_host_sessions` (`completed` rows untouched, one event per recovered Session).

New, for fixes 1–4: `test_second_wait_returns_same_result_without_rerun`, `test_wait_on_unknown_session_raises`,
`test_interrupt_records_exactly_one_terminal_event` (interrupt while the fake is at `Hang()`, then `wait()`: exactly one
`session.interrupted` event in the store), `test_second_interrupt_records_nothing`,
`test_sdk_session_id_from_result_is_stored`.

Done when `uv run pytest --collect-only -q tests/integration/test_session_manager.py` lists all 23 names, and each test
fails if the behaviour it names is broken.

## How to work

1. Write the new and missing tests first. Run them on your current code; they fail for the expected reason. Save that
   output (RED).
2. Fix the code. Run `uv run pytest tests/integration/test_session_manager.py -v` (all pass), then `bash scripts/check.sh`
   (exit 0). Save both outputs (GREEN).
3. Commit on `m2.2-lifecycle`, files staged by name. Messages start with `fix(session-manager):` and end with `(M2.2)`;
   one or two commits.
4. Write the report "/Users/nishchalbasyal/code/AI System/.superpowers/parallel-dev/reports/codex-M2.2-task-5-fixes.md":
   one line per item 1–9 (fixed / not fixed and why), the 23 test names, the RED and GREEN counts, the check.sh result,
   the commit ids.

## Rules (unchanged from your first prompt)

- Your files only: `backend/agentos/pillars/session_manager/*`, `tests/integration/test_session_manager.py`, and deleting
  the two placeholder unit files. Do NOT edit `backend/agentos/infrastructure/` (including `FakeRuntime`), any
  `conftest.py`, `tests/integration/test_migrations.py`, models, migrations, `pyproject.toml`, `uv.lock`, the plan or docs.
- Tests use only `FakeRuntime`; the Session Manager never imports `claude_agent_sdk` or another Pillar.
- The model call runs outside any database transaction. Never commit or roll back the EventBus's session yourself.
- `failure_reason` and `progress` hold only fixed codes plus exception class names; never `str(exc)`, a prompt or a
  transcript.
- Never open, print or copy any `.env`; never use or ask for an API key; never touch the developer database or another
  test stack. Work only in your worktree (plus the report file). No push, merge, rebase, amend, force, or other branch.
- If an item conflicts with the plan or needs a file outside your list: STOP, write it in the report, tell the owner.
- If a test fails and you cannot see why after two attempts, stop and report it with the output.

When done, reply: "M2.2 lifecycle fixes done", the commit ids, the check.sh result, and one line per item 1–9.
