Resume GitHub issue #59 (Agent package format v1alpha2). Continue in the same worktree, `/Users/nishchalbasyal/code/agentos-m251-03`, on branch `m251/03-package-format-v1alpha2`. Your uncommitted `capabilities.py` and `validator.py` changes are kept; build on them. Everything in your original #59 prompt (`copilot-59-package-format-v1alpha2.md`) still applies; this prompt only unblocks your environment and changes how you verify.

## Your environment is fixed
The controller ran `uv sync --locked` in your worktree from outside your sandbox, so `.venv/` now exists (it is git-ignored) and `.venv/bin/pytest` is there. Your sandbox cannot write `~/.cache/uv`, so point uv's cache inside the ignored `.venv` before any `uv` command:
```
cd /Users/nishchalbasyal/code/agentos-m251-03
export UV_CACHE_DIR=/Users/nishchalbasyal/code/agentos-m251-03/.venv/uv-cache UV_OFFLINE=1
export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-m251-03 AGENTOS_TEST_DB_PORT=55446 AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-m251-03 AGENTOS_VERIFY_DB_PORT=55456
uv run pytest tests/unit/services/packages -q
```
If `uv run` still fails, use the venv directly: `.venv/bin/python -m pytest …`, `.venv/bin/ruff …`, `.venv/bin/mypy`, `.venv/bin/lint-imports`. Say in your report which one you used.

## How to verify in your sandbox
Your sandbox also cannot reach the local test database, so do not run the integration tests. Before each commit run the static checks and the unit tests only:
```
bash scripts/check.sh tests/unit
```
(`check.sh` passes its arguments to pytest.) It must exit 0. The controller runs the full suite with the database before accepting.

## What is left (from your report)
1. Tests first for every acceptance criterion (v1alpha2 valid and installs; v1alpha1 still valid, installs, and converts role → only capability and runtime → one-item list; v1alpha2 without `capabilities` rejected with a reason; unknown capability installs with a warning). Show them failing for the expected reason against the state before your validator change, or explain if the order makes that impossible now.
2. Finish and check `validator.py` against those tests. Do not change the `O_NOFOLLOW` / `O_DIRECTORY` handling.
3. `docs/AGENT_PACKAGE_SPEC.md`: v1alpha2 and the v1alpha1 compatibility rule.
4. One v1alpha2 example under `agent_templates/`; leave the existing v1alpha1 template unchanged.
5. `docs/IMPLEMENTATION_STATUS.md`: one line.
6. Commit in small steps on `m251/03-package-format-v1alpha2`, messages ending `(#59)`.

## Rules (unchanged)
Only the files allowed by the original prompt. No `.env`, no API keys, no push, no amend, no force, never touch GitHub issues, never edit `/Users/nishchalbasyal/code/AI System`.

## Report (in chat)
Use the report list from the original prompt, including the full capability vocabulary for the owner to review.
