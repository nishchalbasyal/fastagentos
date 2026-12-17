You are implementing GitHub issue #60, "OpenAI key patterns in redaction", for AgentOS (repo `nishchalbasyal/fastagentos`, public). It is ticket 04 of the Desktop Beta breakdown (spec: issue #56). The issue is your requirements: https://github.com/nishchalbasyal/fastagentos/issues/60

## Goal
OpenAI-style API keys and tokens are redacted from event payloads and logs, the same way Anthropic keys already are, so a second provider can't leak a credential into the database or logs.

## Acceptance criteria (your definition of done)
- [ ] Known OpenAI key formats are matched and redacted (at least `sk-...`, `sk-proj-...`, `sk-svcacct-...`, `sk-admin-...`; check what the existing Anthropic patterns do for length and word boundaries, and match that style)
- [ ] Existing Anthropic patterns still match (keep their tests green; add one test proving an Anthropic key is not double-handled or broken by the new OpenAI patterns, because `sk-ant-...` also starts with `sk-`)
- [ ] Tests use synthetic keys only, never real ones (build them in the test, e.g. `"sk-proj-" + "A" * 48`)

## Setup (once)
Run in a terminal:
```
git -C "/Users/nishchalbasyal/code/AI System" fetch origin
git -C "/Users/nishchalbasyal/code/AI System" worktree add ../agentos-m251-04 -b m251/04-openai-key-redaction origin/main
cd /Users/nishchalbasyal/code/agentos-m251-04
export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-m251-04 AGENTOS_TEST_DB_PORT=55445 AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-m251-04 AGENTOS_VERIFY_DB_PORT=55455
```
Work only in `/Users/nishchalbasyal/code/agentos-m251-04`. Run every test and `scripts/check.sh` only with those four variables set.

## Read first, in this order (and nothing else unless you need it)
1. `AGENTS.md`
2. `GLOSSARY.md`
3. `docs/SECURITY.md` (credentials section)
4. `backend/agentos/core/secret_patterns.py`
5. `backend/agentos/infrastructure/events/redaction.py`
6. the existing tests for those two files (find them with `grep -rl secret_patterns tests`)

## You may create or change only
- `backend/agentos/core/secret_patterns.py`
- `backend/agentos/infrastructure/events/redaction.py`
- the matching tests
- `docs/IMPLEMENTATION_STATUS.md` (one line, at the end)

Anything else: stop and say why in your report. Never touch `pyproject.toml`, `uv.lock` or migrations.

## How to work
1. Write the tests first. Run them; they must fail for the expected reason (the OpenAI key is not redacted). Save the output.
2. Add the patterns. Run the targeted tests (pass), then `bash scripts/check.sh` (must exit 0). Save the output.
3. Commit on `m251/04-openai-key-redaction` only, files staged by name, message:
   `feat(security): redact OpenAI key patterns (#60)`
4. Add the one line to `docs/IMPLEMENTATION_STATUS.md` and commit it, or include it in the same commit.

## Hard rules
- Never open, print or copy any `.env`. Never use, paste or ask for a real API key, Anthropic or OpenAI.
- Never edit files in `/Users/nishchalbasyal/code/AI System`. Never touch the developer database (`agentos-postgres-1`) or another worktree's test stack.
- No push, no merge, no rebase onto anything but `origin/main`, no amend, no force. The owner pushes and opens the PR.
- Never create, edit, comment on or close GitHub issues.
- If a test fails and you cannot see why after two attempts, stop and report it with the output.

## Report (reply in chat when done, no report file)
1. "#60 done" and the commit ids
2. every file changed
3. the test names you added; RED result (failing count and reason) and GREEN result (passing count)
4. the last lines of `scripts/check.sh` output and its exit code
5. the acceptance criteria above, each ticked or explained
6. a ready-to-paste PR description: title, "Closes #60", files changed, commands run and results, criteria ticked
7. anything you were unsure about (for example, a key format you chose not to match, and why)
