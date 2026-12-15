# database/migrations — Alembic revisions

- **Status:** one revision, `0001` (M2.1): `projects`, `events` (append-only) and `user_settings`, as in [DATABASE_SCHEMA.md](../../docs/DATABASE_SCHEMA.md). Later milestones add the other tables as new revisions. Run `uv run alembic upgrade head` from the repository root.
- Alembic's `script_location` points here. Never edit a revision that has been applied anywhere; add a new one.
