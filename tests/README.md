# tests

Pytest is the single test runner (Playwright through `pytest-playwright`). M2.1 created `unit/` and `integration/` (88 tests, run by `scripts/check.sh`); `end_to_end/` and `agent_evaluations/` do not exist yet. The planned layout:

- `unit/`: no database, no Docker, no network. Each pillar and service is tested against fakes of its dependencies.
- `integration/`: a real PostgreSQL (an isolated compose project), real git in temp repos, and Docker for the isolation tests.
- `end_to_end/`: the UI and API through Playwright.
- `agent_evaluations/`: benchmark tasks from agent packages. These are opt-in, because they spend model budget.

Integration tests start their own PostgreSQL (compose project `agentos-test`, port 55440, a temporary env file and a generated password) and remove it afterwards. By default the project is `agentos-test` and the port is 55440; parallel worktrees override them with `AGENTOS_TEST_COMPOSE_PROJECT` (only `agentos-test` or `agentos-test-` plus `[a-z0-9][a-z0-9_-]*` is accepted, so a teardown can never target your `agentos` database) and `AGENTOS_TEST_DB_PORT` (1024 to 65535; 55432 is refused). They never touch the developer database or `.env`. Phase 1's checks are in [`scripts/verify-foundation.sh`](../scripts/verify-foundation.sh).
