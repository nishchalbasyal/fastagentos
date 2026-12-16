READY TO SEND (Copilot, the same chat as #4/#8 or a new one). Fix round 1 for #4 (Claude adapter) and #8 (SDK-in-container probe).

Claude reviewed your commits 3fe7870, 1fcfb02 and 6319769 on `m2.2-claude-adapter`. Verdict: no credential leak, the host
Session is tool-free and isolated, and the probe cannot leak the key into the container. Two things must be fixed before
#4 can merge into `m2.2-session-manager` and before the owner runs #8. Work only in your own worktree
"/Users/nishchalbasyal/code/agentos-m2.2-adapter" on branch `m2.2-claude-adapter`, with NEW commits on top
(no amend, no rebase, no merge). Every path below is relative to that worktree.

## Required

**A1. `sessions_root` means two different folders, so the real wiring fails.**
The Session Manager is given `<root>` and builds `cwd = <root>/sessions/<session_id>` and `config_dir = cwd/claude`
(the shared folder rule in `docs/superpowers/plans/2026-12-16-m2.2-session-manager.md`, Task 4,
`test_host_options_disable_tools_and_setting_sources`). `ClaudeRuntime.__init__` in
`backend/agentos/infrastructure/runtime/claude/runtime.py` instead checks `cwd.parent == sessions_root`, so it only works
when given `<root>/sessions`. Wired with the same `<root>` as the Session Manager, every real Session raises `ValueError`.
Fix:
- `ClaudeRuntime(root: Path)` takes the same `<root>` as the Session Manager and requires `cwd.parent == root / "sessions"`.
  Keep every other check (one direct child, `config_dir == cwd / "claude"`, no symlinks, empty folder, mode 0700).
- Update `tests/unit/infrastructure/runtime/test_claude_runtime.py` and `tests/integration/test_claude_runtime.py`:
  construct with `tmp_path` and build requests under `tmp_path / "sessions" / <id>`.
- Add `test_runtime_accepts_session_manager_layout`: `ClaudeRuntime(tmp_path)` accepts
  `cwd = tmp_path / "sessions" / "s1"`, and rejects `cwd = tmp_path / "s1"` with `ValueError`.

**P1. The probe cannot prove streaming.**
`scripts/probe_sdk_proxy.py:126` forwards with `response.read(64 * 1024)`, which waits to fill 64 KiB or for the end of
the stream, and `scripts/probe-sdk-container.sh` (around lines 129-137) only counts `content_block_delta` events, which
still arrive in order when everything is delivered at once. Fix:
- Forward with `response.read1(64 * 1024)`.
- In the probe, record the monotonic time of the first text delta and of the result; require at least two text deltas
  before the result; print both times and the gap. A pass means deltas arrived before the result.
- Keep the probe credential-free in its default checks; do not run the real probe yourself.

## Also fix in this round (small)
- **A3.** Pass `strict_mcp_config=True` in the SDK options; extend the options test to assert it.
- **A4.** Create the `<root>/sessions` folder itself with mode 0700 (not the umask default); assert it in a unit test.
- **P2.** The proxy forwards any method and path. Allow only `POST /v1/messages` and `POST /v1/messages/count_tokens`;
  answer 403 to everything else; add a credential-free test or probe check for a refused path.

Do NOT do A2 (environment scrubbing) now; it is required before M2.7 and tracked separately.

## Rules
- Test first: write or change the failing test, see it fail, then fix. Run `scripts/check.sh` before each commit; it must exit 0.
- Never open, print or ask for `.env` or the API key. Do not run the real-call test or the container probe: the owner runs them.
- Do not create, edit, comment on or close GitHub issues. Do not push. Do not touch other branches or worktrees.
- Use the words in `GLOSSARY.md` in product text ("Session", "Specialist").

## Report (reply in this chat; the owner passes it to Claude)
1. Commits (hash + subject) for A1, P1, A3, A4, P2.
2. Changed files.
3. New and changed test names, and the `scripts/check.sh` result (passed count).
4. Anything you could not fix, and why. Do not silently skip a required fix.
5. The exact command the owner should run for the real call (#4) and for the probe (#8).
