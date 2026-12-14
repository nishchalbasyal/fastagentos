# tests

Pytest is the single test runner (Playwright through `pytest-playwright`). The layout is created in Phase 2:

- `unit/`: no database, no Docker, no network. Each pillar and service is tested against fakes of its dependencies.
- `integration/`: a real PostgreSQL (an isolated compose project), real git in temp repos, and Docker for the isolation tests.
- `end_to_end/`: the UI and API through Playwright.
- `agent_evaluations/`: benchmark tasks from agent packages. These are opt-in, because they spend model budget.

Phase 1's only automated checks are in [`scripts/verify-foundation.sh`](../scripts/verify-foundation.sh).
