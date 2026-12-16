READY TO SEND (Copilot, a NEW chat; it does not disturb your #4 work, which is in another folder).

Claude checked your M2.4 plan:
"/Users/nishchalbasyal/code/AI System/.superpowers/plan-drafts/2026-12-16-m2.4-repo-manager.md".
Good work: fixes 1–3 and 5–17 hold, and the task → issue order matches the GitHub blocking links. Apply the corrections
below, then move the plan to its real place and commit it. Change nothing else.

A. Step 0: the test variable is in `tests/integration/compose_env.py`, not `tests/conftest.py`. Replace
   "In `tests/conftest.py`, check for `AGENTOS_TEST_COMPOSE_PROJECT`" with
   "In `tests/integration/compose_env.py`, check for `AGENTOS_TEST_COMPOSE_PROJECT`". (Otherwise Step 0 stops wrongly.)
B. Header link (fix 13): the plan lives in docs/superpowers/plans/, so the spec link must be
   `../specs/2026-12-16-first-three-pillars-spec.md`, not `../../docs/superpowers/specs/...`. Check every link: `../../X.md`
   is right only for files directly in docs/.
C. Fix 4(c) is only partly applied. In Global Constraints and Task 1 say exactly: "User-derived refs are always passed as
   full `refs/heads/<name>` after `--end-of-options`; paths always after `--`."
D. One name for the root folder: use `workspaces_root` everywhere (constructor, Task 3 text and tests). Replace every
   `worktrees_root`. The path stays `<workspaces_root>/<project_id>/<task_id>`.
E. Task 5 lock test is wrong for this mechanism: merge-tree, commit-tree and update-ref never use the index, so a held
   `index.lock` does not block integrate. The lock that blocks it is the ref lock. Replace
   `test_integrate_retries_index_lock_three_times_then_names_lock` with
   `test_integrate_retries_held_ref_lock_three_times_then_names_lock`: create
   `<git-common-dir>/refs/heads/agentos/demo/integration.lock` containing `held`, call integrate → exactly three update-ref
   attempts with backoff; the error names that exact lock path; the lock file is still byte-for-byte `held`; the Integration
   ref is unchanged; no marker files. In Task 4 add `test_snapshot_retries_held_index_lock_three_times_then_names_lock`:
   create the Worktree's own index lock, `<git-common-dir>/worktrees/<worktree name>/index.lock` → three attempts, the error
   names that path, the lock is unchanged, no commit is made. Never delete a lock.
F. Task 8: remove `tests/unit/pillars/repo_manager/test_acceptance_status.py` and every row of its table (tests that read
   docs/IMPLEMENTATION_STATUS.md are brittle, and four rows repeat test names from other files). Task 8 has no new tests:
   its steps are "write the status section (keep the list of what it must record)", check.sh, verify-foundation, review.
   Remove that file from the File structure table too.
G. Ruling on Open question 1 (branch retention), following CORE_PILLARS §9:
   - `remove_workspace` removes the Worktree folder and its git registration and marks the row `removed`, but KEEPS the
     task branch. Test `test_remove_workspace_keeps_task_branch`: after remove, the branch still exists at `head_commit`.
   - `reconcile` also handles leftover task branches after a crash: a `refs/heads/agentos/<slug>/task-*` branch with no
     stored workspace row is deleted only if its tip is already in the Integration branch (`git merge-base --is-ancestor`),
     using `git update-ref -d <ref> <old>`. Otherwise it is kept and listed in `ReconcileReport` as an orphan branch kept.
     Tests: `test_reconcile_deletes_merged_orphan_task_branch`, `test_reconcile_keeps_unmerged_orphan_task_branch`.
   - Deleting the kept task branches when a Project is completed or cancelled belongs to M2.6; write that in the status list.
   - Delete the "do not choose a branch-deletion policy" paragraph, Open question 1, and the Task 7/8 lines that block
     acceptance on it.
H. Ruling on Open question 2 (inspection detection): out of scope for M2.4. `RepoInspection` holds only the validation facts:
   canonical path, base branch, base commit, dirty sets, object format, git version. Detecting languages, package managers
   and commands is deferred; record it as a known limitation in the status list. Never run a detected command. Delete Open
   question 2 (leave the "Open questions" heading with "None.").
I. Revision log: add one line, "Controller rulings 2026-12-16: A–H applied (Step 0 path, spec link, --end-of-options,
   workspaces_root, ref-lock and index-lock tests, no status-doc tests, task branches kept until M2.6 with merged orphans
   pruned by reconcile, inspection detection deferred)."

Then put the plan in its real place and commit it (these are the only git commands you run):
  cp "/Users/nishchalbasyal/code/AI System/.superpowers/plan-drafts/2026-12-16-m2.4-repo-manager.md" \
     "/Users/nishchalbasyal/code/agentos-m2.4/docs/superpowers/plans/2026-12-16-m2.4-repo-manager.md"
  cd "/Users/nishchalbasyal/code/agentos-m2.4"
  python3 scripts/check_doc_links.py .        # must print no broken link
  git add docs/superpowers/plans/2026-12-16-m2.4-repo-manager.md
  git commit -m "docs(plan): M2.4 Repo Manager implementation plan (M2.4)"

Rules: no code; no tests, docker or alembic; never open `.env`; no push, merge, rebase or amend; no branch other than
`m2.4-repo-manager`. Reply with: one line per correction A–I (applied / not applied — why), the doc-link result, and the
commit id. Then STOP.
