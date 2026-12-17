You are implementing GitHub issue #61, "Docker endpoint discovery and readiness", for AgentOS (repo `nishchalbasyal/fastagentos`, public). It is ticket 05 of the Desktop Beta breakdown (spec: issue #56). The issue is your requirements: https://github.com/nishchalbasyal/fastagentos/issues/61

Three later tickets wait on this one (#68 Runner image, #74 Resource inventory, #87 Backend CLI and PostgreSQL), so keep the public interface small and stable.

## Goal
The backend finds Docker through the active Docker context (the macOS socket under `~/.docker/run/`, the Windows named pipe) instead of assuming a path. It reports exactly one of: **ready, not installed, not running, starting, Windows-containers mode**, each with a one-line fix. The report is available from a CLI command and in the health endpoint. Docker Desktop is the supported engine; other engines are reported as unsupported.

## Acceptance criteria (your definition of done)
- [ ] A new `agentos doctor` CLI command prints the Docker readiness and exits non-zero when not ready
- [ ] `GET /api/health` includes Docker readiness (and stays fast: put a short timeout on the probe; a slow or missing Docker must not hang the health endpoint)
- [ ] Unit tests cover every state with a fake Docker client; no real Docker is needed for these tests
- [ ] The code lives in `agentos.infrastructure.isolation` (new package), the only package allowed to talk to Docker (existing import-linter rule in `pyproject.toml`)
- [ ] Verified by hand on the Windows laptop (Docker Desktop stopped, running, Windows-containers mode). **You cannot do this step.** Write the exact commands for the owner in your report; the owner runs them and notes the result in the PR.

## Design constraints set by the controller
- **No new dependency in this ticket.** There is no Docker library in `pyproject.toml`. Talk to Docker through the `docker` CLI (`docker context inspect`, `docker info --format ...`, `docker version`) with `asyncio.create_subprocess_exec` (argument list, never a shell string) and a timeout. Put it behind a small Protocol (e.g. `DockerProbe`) so tests use a fake. If you are convinced a library is required, stop and explain in your report; adding one needs a separate dependency-only PR with an ADR note.
- Public surface: one readiness DTO (state enum + engine name + endpoint + one-line fix) and one async function or class that returns it. Later tickets import only that, so keep it in the package's `__init__` or `interface.py`.
- "not installed" = `docker` binary not found on PATH. "starting" and "not running" must be told apart only from what the CLI actually reports; document how you decide in a docstring.
- Never start, stop or reconfigure Docker. Read-only probes only.

## Setup (once)
**Update 2026-12-17:** the controller already created the worktree `/Users/nishchalbasyal/code/agentos-cpp-05` on branch `cross-platform-prefactor/05-docker-endpoint-discovery` and ran `uv sync` there. Skip the two `git` commands below; just `cd` into it and export. If you work in a sandbox:
- also `export UV_CACHE_DIR=/Users/nishchalbasyal/code/agentos-cpp-05/.venv/uv-cache UV_OFFLINE=1` (the sandbox cannot write `~/.cache/uv`);
- the sandbox cannot reach the local test database, so verify with `bash scripts/check.sh tests/unit` (static checks + unit tests; must exit 0) instead of the full check. The controller runs the full suite before accepting.

Run in a terminal:
```
git -C "/Users/nishchalbasyal/code/AI System" fetch origin
git -C "/Users/nishchalbasyal/code/AI System" worktree add ../agentos-cpp-05 -b cross-platform-prefactor/05-docker-endpoint-discovery origin/main
cd /Users/nishchalbasyal/code/agentos-cpp-05
export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-cpp-05 AGENTOS_TEST_DB_PORT=55447 AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-cpp-05 AGENTOS_VERIFY_DB_PORT=55457
```
Work only in `/Users/nishchalbasyal/code/agentos-cpp-05`. Run every test and `scripts/check.sh` only with those four variables set.

## Read first, in this order
1. `AGENTS.md`
2. `GLOSSARY.md`
3. `docs/decisions/0019-desktop-beta-platforms-and-distribution.md` (§5)
4. `docs/SYSTEM_ARCHITECTURE.md` §4 (module layout)
5. `backend/agentos/cli.py`, `backend/agentos/api/health.py`
6. the import-linter contracts in `pyproject.toml` (read only)

## You may create or change only
- `backend/agentos/infrastructure/isolation/**` (new package)
- `backend/agentos/cli.py`
- `backend/agentos/api/health.py`
- `tests/unit/infrastructure/isolation/**` (new), plus the existing health/CLI tests if they need the new field
- `docs/IMPLEMENTATION_STATUS.md` (one line)
- `docs/development/LOCAL_SETUP.md` (how to run the readiness command)

Anything else: stop and say why. Never touch `pyproject.toml`, `uv.lock` or migrations.

## How to work, in small commits
1. Tests first: one per state, plus CLI exit code and the health field. Run them; they must fail for the expected reason. Save the output.
2. Implement. Targeted tests (pass), then `bash scripts/check.sh` (must exit 0). Save the output.
3. Commit on `cross-platform-prefactor/05-docker-endpoint-discovery` only, files staged by name, conventional messages ending `(#61)`.
4. Docs commit last (`LOCAL_SETUP.md`, `IMPLEMENTATION_STATUS.md`).

## Hard rules
- Never open, print or copy any `.env`. Never use or ask for an API key.
- Never edit files in `/Users/nishchalbasyal/code/AI System`. Never touch the developer database (`agentos-postgres-1`) or another worktree's test stack.
- No push, no merge, no amend, no force. The owner pushes and opens the PR.
- Never create, edit, comment on or close GitHub issues.
- If a test fails and you cannot see why after two attempts, stop and report it with the output. Do not improvise around the design constraints.

## Report (reply in chat when done, no report file)
1. "#61 done" and the commit ids
2. every file changed
3. the test names; RED result (failing count and reason) and GREEN result (passing count)
4. the last lines of `scripts/check.sh` output and its exit code
5. the acceptance criteria, each ticked or explained
6. the public interface later tickets will import (names and signatures)
7. the exact commands the owner runs on the Windows laptop for the three hand checks, and what output each should show
8. a ready-to-paste PR description: title, "Closes #61", files changed, commands run and results, criteria ticked
9. anything you were unsure about
