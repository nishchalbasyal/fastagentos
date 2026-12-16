# Parallel development contract: M2.2, M2.3, M2.4 (binding for all three plans)

Decided 2026-12-15 by the controller at the owner's request ("use the other agents, finish faster").
M2.2 Session Manager, M2.3 MultiAgent Manager and M2.4 Repo Manager depend only on M2.1
(docs/DEVELOPMENT_ROADMAP.md, dependency graph), so they are planned now and built in parallel
after the owner merges M2.1. M2.5 (needs M2.2) and M2.6 (needs M2.2–M2.5) come after.

Every plan copies the rules below into its own "Global Constraints" section, so the plan stands
alone when executed in its own worktree.

## 1. Base, branches, worktrees
- Base: `main` after the owner merges `m2.1-foundation`. No milestone code before that merge.
- One branch + one git worktree per milestone, beside the main checkout:
  | Milestone | Branch | Worktree |
  |---|---|---|
  | M2.2 | `m2.2-session-manager` | `../agentos-m2.2` |
  | M2.3 | `m2.3-multiagent-manager` | `../agentos-m2.3` |
  | M2.4 | `m2.4-repo-manager` | `../agentos-m2.4` |
- Never work in the main checkout (`/Users/nishchalbasyal/code/AI System`): it holds the owner's
  `.env` and developer database config. Never touch the developer DB (`agentos-postgres-1`).

## 2. Test databases (no collisions between worktrees)
A small change on `main` right after the M2.1 merge (done by the controller, before the branches are
cut) makes the compose project names configurable. Each worktree then exports:
| Milestone | `AGENTOS_TEST_COMPOSE_PROJECT` | `AGENTOS_TEST_DB_PORT` | `AGENTOS_VERIFY_COMPOSE_PROJECT` | `AGENTOS_VERIFY_DB_PORT` |
|---|---|---|---|---|
| M2.2 | `agentos-test-m22` | `55441` | `agentos-verify-m22` | `55451` |
| M2.3 | `agentos-test-m23` | `55442` | `agentos-verify-m23` | `55452` |
| M2.4 | `agentos-test-m24` | `55443` | `agentos-verify-m24` | `55453` |
| M2.5 | `agentos-test-m25` | `55444` | `agentos-verify-m25` | `55454` |
Plans state these values in their setup step and never assume `agentos-test`/`55440` or `agentos-verify`/`55439`.

## 3. Migrations
- Revision ids: M2.2 → `0002`, M2.3 → `0003`, M2.4 → `0004`. On its own branch each has
  `down_revision = "0001"`. `0001` is never edited.
- Merge order is M2.2 → M2.3 → M2.4. At integration the controller re-chains `down_revision`
  (0003 → 0002, 0004 → 0003) in a follow-up commit and re-runs the migration tests.
- Foreign keys: a milestone declares a FK only to a table that exists in M2.1 (`projects`, …) or that
  it creates itself. A column that refers to another milestone's table is a nullable UUID column
  with no FK; the FK is added later — by the owning milestone for M2.5–M2.8 targets, and by the
  controller in one link revision after M2.2–M2.4 are all merged for references among those three.
  Each plan lists the FKs it defers, and M2.2 records this choice in an ADR (next free number in
  docs/decisions/).
- ORM models: append this milestone's models to
  `backend/agentos/infrastructure/storage/postgres/models.py` in one block at the end of the file,
  headed `# --- M2.x <Pillar name> ---`. Do not edit the M2.1 models.

## 4. Shared files
- Code lives under the milestone's own package (`backend/agentos/pillars/<pillar>/`, plus
  `infrastructure/runtime/` for M2.2) per docs/SYSTEM_ARCHITECTURE.md §4. No pillar imports another
  pillar; anything a parallel milestone needs from another is an interface it defines locally per
  docs/CORE_PILLARS.md, never an import of the other branch's code.
- `pyproject.toml`: add-only (dependencies, mypy files, import-linter contracts). Only M2.2 adds a
  runtime dependency (`claude-agent-sdk`, version re-checked on PyPI on the day the plan is written).
  `uv.lock` conflicts are resolved by the controller with `uv lock` at merge.
- `docs/IMPLEMENTATION_STATUS.md`: each milestone appends only its own `## M2.x …` section.
  `docs/NEXT_PHASE_HANDOFF.md` and `docs/DEVELOPMENT_ROADMAP.md` are updated by the controller after
  the merges, not by milestone branches.
- `scripts/check.sh` and `scripts/verify-foundation.sh` must stay green on each branch.

## 5. Plan format and process
- Same format as `docs/superpowers/plans/2026-12-14-m2.1-foundation.md`: header, Global Constraints,
  Review Focus, then test-first tasks with exact file paths, exact test cases and expected outputs,
  and a final acceptance/documentation task.
- Execution: subagent-driven (fresh implementer + fresh reviewer per task), as for M2.1.
- M2.2's first task is the D1 redaction fix (see `.superpowers/m2.2-prep/m2.2-prep.md` §3), before
  any API key enters the process.
- Owner decisions a plan cannot make are listed at the top of the plan under "Open questions for
  the owner", each with a recommended default, so execution is not blocked.

## 7. Amendments — 2026-12-15 (owner-approved: "proceed with the plan exactly as proposed")
From the combined plan review (`.superpowers/parallel-dev/reports/claude-m2.2-m2.4-plan-review.md`, "Cross-plan conflicts" #n).
These bind all three plans and override anything above that conflicts. Owner decisions Q1–Q11: master-plan.md "Owner decisions".
- A1 (#1, #2) No branch edits `tests/integration/test_migrations.py`. Each milestone's schema tests go in
  `tests/integration/test_m2{2,3,4}_migrations.py`, upgrade to the milestone's own revision id on `fresh_db_url`, and assert
  subsets; ancestry via `ScriptDirectory`. The controller's pre-branch commit on `main` relaxes the exact M2.1 table-set
  assertion to a subset and restores an exact-set test after integration.
- A2 (#3) Session Manager → Repo Manager snapshot port, exactly:
  `async def snapshot(self, workspace_id: uuid.UUID, message: str) -> str | None`. No NewTypes in any cross-pillar signature
  until the integration.
- A3 (#4) M2.3 drops availability tracking (Q1). M2.2 sets `Event.project_id/task_id/agent_instance_id/session_id` and the
  terminal payload `{session_id, role, status, reason, checkpoint_id, cost_usd, turns}`.
- A4 (#5) `WorkerSpec.model` stays a tier (`fast/default/deep`); `SessionSpec.model` stays a concrete id; mapping in M2.6.
- A5 (#6) No reads of the Master Agent's tables (CORE_PILLARS §2 rule 3): M2.3 adds
  `TaskAssignmentContext.project_max_concurrency`; M2.4 adds a `slug` parameter to `prepare` and a `project_id` parameter to
  `create_workspace`. The controller updates the CORE_PILLARS signatures at integration.
- A6 (#7) M2.4 final delivery emits a new event `repo.repository.delivered` (controller adds it to CORE_PILLARS §10 after the merge).
- A7 (#8) `backend/agentos/pillars/__init__.py` and `tests/unit/pillars/__init__.py` are 0-byte files on every branch that needs them.
- A8 (#9) `models.py`: top-of-file edits only inside the existing `from sqlalchemy import (...)` list; append new models at the
  end. The controller union-merges models.py, IMPLEMENTATION_STATUS and uv.lock in merge order, then runs `uv lock`.
- A9 (#10) No branch edits `tests/conftest.py` or `tests/integration/conftest.py`. Fixtures copied locally or into a
  pillar-local conftest; fakes are test-local; no shared `InMemoryEventBus` in `backend/`.
- A10 (#11) Plans link docs as `../../X.md` (relative to `docs/superpowers/plans/`) and name `.superpowers/` files in plain text.
- A11 (#12) M2.3 also owns `backend/agentos/services/packages/`; no other milestone touches it.
- A12 (#13) M2.3 adds a static test that `services.packages` never reads class-P tables; the controller adds the
  pillar-interface import contract at integration.
- A13 (#14) Every pillar puts its public DTOs and Protocol in `interface.py`.
- A14 (#15) ADR 0013 (written in M2.2) lists every deferred FK across M2.2–M2.4 plus the NOT NULL on `workspaces.task_id`
  that M2.6 restores. The FK link revision is `0005` (controller, at integration); M2.5 starts at `0006`.
- A15 (#16) Event actors: `session_manager`, `multi_agent_manager`, `packages`, `repo_manager`. Every on-disk root (sessions,
  packages, workspaces) is a constructor parameter; tests use `tmp_path` and never touch `~/.agentos`.
- A16 (#17) Each plan starts with Step 0: grep `tests/conftest.py` and `scripts/verify-foundation.sh` for
  `AGENTOS_TEST_COMPOSE_PROJECT` and `AGENTOS_VERIFY_DB_PORT`; stop if absent (the controller's pre-branch commit adds them),
  then export the four per-worktree values from §2.
