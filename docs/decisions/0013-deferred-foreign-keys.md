# 0013. Deferred foreign keys across milestones M2.2–M2.4

- Status: Accepted
- Date: 2026-12-16

## Context

[DATABASE_SCHEMA.md](../DATABASE_SCHEMA.md) designs foreign keys between tables that different milestones create. M2.2 (Session Manager), M2.3 (MultiAgent Manager) and M2.4 (Repo Manager) are built in parallel, each on its own branch. Each branch has its own migration that starts from the M2.1 revision `0001`:
- `0002`: `sessions`, `checkpoints` (M2.2);
- `0003`: `agents`, `agent_versions`, `agent_skills`, `agent_instances`, `package_installations` (M2.3);
- `0004`: `repositories`, `workspaces` (M2.4).

A foreign key needs the referenced table to exist. A `sessions.workspace_id` key to `workspaces`, for example, cannot be created on the M2.2 branch, because `workspaces` exists only on the M2.4 branch. Several referenced tables, such as `tasks`, `execution_grants` and `resource_allocations`, arrive even later (M2.6–M2.8).

## Decision

A column that references a table owned by another milestone, or by a later one, is created as a **nullable `uuid` with no foreign key**. The link is added by whoever first has both tables. A migration may create foreign keys only to M2.1 tables (`projects`) or to its own milestone's tables.

Every deferred link, and when it is added:

| Column | References | Added by | Notes |
|---|---|---|---|
| `sessions.agent_instance_id` | `agent_instances` ON DELETE SET NULL | link revision `0005` (controller, at the M2.2–M2.4 integration) | The CHECK "required when `role = 'worker'`" exists from `0002`. |
| `sessions.workspace_id` | `workspaces` ON DELETE SET NULL | link revision `0005` | |
| `sessions.task_id` | `tasks` ON DELETE SET NULL | M2.6, with `tasks` | |
| `sessions.grant_id` | `execution_grants` ON DELETE RESTRICT | M2.7, with `execution_grants` | |
| `sessions.allocation_id` | `resource_allocations` ON DELETE SET NULL | M2.8, with `resource_allocations` | |
| `workspaces.task_id` | `tasks` ON DELETE CASCADE | M2.6, with `tasks` | M2.4 creates it nullable. M2.6 also restores its designed NOT NULL. |
| `tasks.agent_instance_id` | `agent_instances` ON DELETE SET NULL | M2.6, with `tasks` | Both tables exist by then; listed so M2.6 does not miss it. |
| `evaluations.task_id` | `tasks` ON DELETE CASCADE | M2.6, with `tasks` | M2.5 creates it `NOT NULL` without a foreign key. |

At integration the controller re-chains the revisions in merge order: `0003` follows `0002`, and `0004` follows `0003`. It then adds `0005` with the two cross-milestone links above. M2.5 starts at `0006`.

## Consequences

- Each milestone's migration and tests stand alone. A branch never needs another branch's tables.
- Until a link is added, PostgreSQL does not check the reference. A deferred column can hold an id that matches no row, and deleting the referenced row does not set it to NULL. Only the owning component writes these columns ([CORE_PILLARS.md](../CORE_PILLARS.md) §3), and it writes ids it received from the other component's interface. The link revision fails if a stored id has no matching row, so a bad id surfaces then, and never silently.
- `test_m22_migrations.py::test_deferred_reference_columns_have_no_foreign_keys` checks this list for M2.2 at revision `0002`. The full models-versus-migration comparison at `head` (`test_migrations.py::test_models_match_migration`) keeps the models in step as each link is added.
- When a later milestone adds a link, it adds the `ForeignKey` to the model in the same change, so the comparison at `head` stays green.

## Alternatives considered

- **One shared migration for M2.2–M2.4, written before branching.** Not chosen: every schema fix in one milestone would block the other two, which defeats parallel work.
- **Creating each referenced table early, as an empty stub.** Not chosen: a milestone would create another milestone's table, which breaks single ownership ([DATABASE_SCHEMA.md](../DATABASE_SCHEMA.md) §1), and the owner would have to alter the stub later.
- **Foreign keys declared `NOT VALID` or deferrable.** Not chosen: both still need the referenced table to exist when the key is created.
