Fix round 1 for GitHub issue #60 (OpenAI key patterns in redaction). Continue in the same worktree, `/Users/nishchalbasyal/code/agentos-m251-04`, on branch `m251/04-openai-key-redaction`. Your uncommitted changes there are kept; build on them.

## Controller review of your work
The controller ran the full `scripts/check.sh` outside your sandbox. Your sandbox cannot reach the local test database, which is why you saw 111 connection errors; that is not your fault. With the database reachable the result was **643 passed, 1 failed**, and the failure is caused by your change:

```
tests/integration/pillars/repo_manager/test_repo_manager.py::test_remove_workspace_status_and_event_persist
{'branch': '[REDACTED]'} != {'branch': 'agentos/remove/task-dda2c606cea0'}
```

**Bug (must fix):** the new pattern `sk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]+` matches inside ordinary words: `task-123`, `risk-free`, `desk-top`. In `redaction.py` that replaces whole event strings such as branch names with `[REDACTED]`. In `secret_patterns.py` it is worse: `find_secret` drives the Feedback Agent's `forbidden_content` check and package validation, so any diff or package containing `task-…` would be flagged as leaking a secret.

## Fix
1. Use this pattern in both files (bytes form in `secret_patterns.py`, `str` form in `redaction.py`):
   `(?<![A-Za-z0-9_-])sk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,}`
   It needs a non-word character (or the start) before `sk-`, and at least 20 key characters after the prefix.
2. Add negative tests, test first (they must fail on your current code, then pass), in both test files:
   - not flagged / not redacted: `"agentos/remove/task-dda2c606cea0"`, `"risk-free plan"`, `"desk-top"`, `"fix the task-runner"`, `"sk-short"`
   - still flagged / redacted: `"key=sk-" + "A" * 48`, `'"sk-proj-' + "B" * 48 + '"'`, `"Bearer sk-svcacct-" + "C" * 40`, and your existing four formats
   - the existing Anthropic tests stay green
3. Keep the one line in `docs/IMPLEMENTATION_STATUS.md`, but remove the database-failure note you added there; the controller verifies the integration suite.

## How to verify in your sandbox
Your sandbox cannot run the integration tests. Run the static checks and the unit tests only:
```
cd /Users/nishchalbasyal/code/agentos-m251-04
bash scripts/check.sh tests/unit
```
(`check.sh` passes its arguments to pytest, so this runs ruff, mypy, import-linter, the doc-link check and the unit tests.) It must exit 0. Then commit on `m251/04-openai-key-redaction`, files staged by name:
`feat(security): redact OpenAI key patterns (#60)`

The controller then runs the full suite with the database before accepting.

## Rules (unchanged)
Only the five files you already changed. No real keys, no `.env`, no push, no amend, no force, never touch GitHub issues, never edit `/Users/nishchalbasyal/code/AI System`.

## Report (in chat)
Commit id; RED result of the negative tests (count and reason); GREEN result; last lines and exit code of `bash scripts/check.sh tests/unit`; the final pattern in each file.
