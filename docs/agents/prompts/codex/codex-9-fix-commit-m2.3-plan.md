READY TO SEND (Codex, a NEW chat).

Claude checked your revised M2.3 plan:
"/Users/nishchalbasyal/code/AI System/.superpowers/plan-drafts/2026-12-15-m2.3-multiagent-manager.md".
Good work: fixes 1–6 and 8–19 hold, and the tasks match the GitHub issues and their blocking links. Apply the corrections
below to that draft, then move the plan to its real place and commit it. Change nothing else.

A. Step 0 (fix 20): the test variable is in `tests/integration/compose_env.py`, not `tests/conftest.py`. Replace
   "grep `tests/conftest.py` and `scripts/verify-foundation.sh`" with
   "grep `tests/integration/compose_env.py` for `AGENTOS_TEST_COMPOSE_PROJECT` and `scripts/verify-foundation.sh` for
   `AGENTOS_VERIFY_DB_PORT`". (Otherwise Step 0 stops wrongly.)
B. Task 4a tests (fixes 7 and 14). The task promises "3 unit + 1 integration" but names only 3 tests, and
   `test_install_uses_validated_staged_copy` is folded into another test. Make the list exactly:
   - unit, `tests/unit/services/packages/test_installer.py`: `test_missing_or_denied_approval_has_no_side_effects`,
     `test_approved_install_is_read_only_and_idempotent_and_rejects_conflicting_digest`,
     `test_install_uses_validated_staged_copy` (change a source file after staging → the installed tree still matches the
     digest; files 0444, directories 0555);
   - integration: `test_reference_package_installs_and_records_installation` (one `package_installations` row and one
     `packages.installation.completed` event with exactly `{installation_id, package_id, version, digest_sha256}`).
   Task 4a **creates** `tests/integration/test_multi_agent_manager.py` (it is the first task to touch it); later tasks
   modify it.
C. Task 4a installer text (fix 7). The no-follow check protects the copy from the source, so it applies while reading the
   source: "Walk the source with `lstat` and never follow links. Read each source file through
   `os.open(src, os.O_RDONLY | os.O_NOFOLLOW)`; `os.fstat` the descriptor and accept only a regular file with
   `st_nlink == 1`; write it into a fresh staging directory under the packages root. Then validate the staged copy, and
   `os.rename` it to `<root>/<namespace>/<name>/<version>/`." Replace "Open every staged file with ...".
D. Header: replace the "For agentic execution" paragraph with: "**Execution:** Codex implements the tasks in order,
   tests first, one issue per task. Claude (controller) reviews each issue before it is closed and runs the whole-branch
   review. Steps use checkbox (`- [ ]`) syntax." Replace the body of "Open questions for the owner" with "None. The owner
   approved every default on 2026-12-15 and 2026-12-16."
E. Base and worktree: replace "use `main` after `m2.1-foundation` merges. Create branch `m2.3-multiagent-manager` in
   worktree `../agentos-m2.3`." with "work on branch `m2.3-multiagent-manager` in worktree `../agentos-m2.3` (created at
   1338ea6). M2.2 has since merged into `main`; do not merge or rebase `main` into this branch: the controller does that at
   integration." Keep `down_revision = "0001"` and the re-chain sentence (contract §2).
F. Task 3: rename `test_upgrade_creates_exact_m23_tables` to `test_upgrade_creates_m23_tables`, and delete the sentence
   explaining the old name.
G. Name the issue in every task heading, the same way as the M2.4 plan: Task 1 — issue #10; Task 2a — #11; Task 2b — #12;
   Task 3 — #13; Task 4a — #14; Task 4b — #15; Task 5 — #16; Task 6a — #17; Task 6b — #18; Task 7 — #19; Task 8 — #20.
H. Add at the end a "## Revision log" with one line: "Controller rulings 2026-12-16: A–G applied (Step 0 path, Task 4a
   test names and staged-copy test, no-follow read of the source, executor and no open questions, branch base, migration
   test name, issue numbers in headings)."

Then put the plan in its real place and commit it (these are the only git commands you run):
  mkdir -p "/Users/nishchalbasyal/code/agentos-m2.3/docs/superpowers/plans"
  cp "/Users/nishchalbasyal/code/AI System/.superpowers/plan-drafts/2026-12-15-m2.3-multiagent-manager.md" \
     "/Users/nishchalbasyal/code/agentos-m2.3/docs/superpowers/plans/2026-12-16-m2.3-multiagent-manager.md"
  cd "/Users/nishchalbasyal/code/agentos-m2.3"
  python3 scripts/check_doc_links.py .        # must print no broken link
  git add docs/superpowers/plans/2026-12-16-m2.3-multiagent-manager.md
  git commit -m "docs(plan): M2.3 MultiAgent Manager implementation plan (M2.3)"

Rules: no code; no tests, docker or alembic; never open `.env`; no push, merge, rebase or amend; no branch other than
`m2.3-multiagent-manager`; never create, edit, comment on or close GitHub issues. Reply with: one line per correction A–H
(applied / not applied — why), the doc-link result, and the commit id. Then STOP.
