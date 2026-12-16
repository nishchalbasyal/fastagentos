# AgentOS

AgentOS is an open-source, local-first AI workforce. You describe what you want to build. A **Master Agent** asks clarifying questions, writes a plan for your approval, recruits specialist agents (frontend, backend, QA, DevOps, …) and coordinates their work on your repository. Every agent works inside an isolated container, with only the permissions its task needs. Agents keep persistent identities, configurations and a record of their experience. A separate future site, **AgentOS Hub**, will let people share improved agents as portable packages. Agents always run on your own computer, never on the Hub.

> **Status: Phase 2 in progress. There is nothing to use end to end yet.**
> Milestone M2.1, the Python backend foundation, is done: settings, the database layer, an event log, and `agentos serve` with a health check. The five core pillars, the agents and the web app are not built yet.
> Also here: the architecture documents, the decision records, a local PostgreSQL setup with backup and restore, and an example agent package.
> See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

"AgentOS" is a working name. Several unrelated open-source projects use it, and a final name is an open decision.

## Planned stack

React + TypeScript + Tailwind CSS · Python 3.13 + FastAPI · Claude Agent SDK · PostgreSQL 18 in Docker · SQLAlchemy + Alembic · REST + WebSockets · Docker containers for agent isolation · Git worktrees · Pytest + Playwright.

## Quick start (database only, today)

Requires Docker Desktop (or Docker Engine with Compose v2), git and openssl.

```bash
scripts/init-env.sh             # create .env with a generated database password
docker compose up -d --wait     # PostgreSQL on 127.0.0.1:55432
scripts/db-backup.sh            # back up to backups/
bash scripts/verify-foundation.sh   # run every Phase 1 check on a throwaway database
```

Details are in [docs/development/LOCAL_SETUP.md](docs/development/LOCAL_SETUP.md).

## Where your data goes

- AgentOS stores projects, tasks, agent memory and experience in **your** local PostgreSQL. Nothing is uploaded automatically. There is no telemetry and no required cloud account.
- To work, agents send prompts and the relevant project context to the model provider you configure: Anthropic's API by default, or Amazon Bedrock, Google Vertex AI or Microsoft Foundry. That provider's terms apply to that data.
- You bring your own API key or provider credentials, and you pay that provider for usage. Logging in with a claude.ai subscription is not supported, because Anthropic does not allow third-party products to offer it.
- Publishing an agent to the Hub always takes two explicit actions from you, and only agent definitions can be published. Your code, memory and conversations never can.

AgentOS is an independent project. It is not Claude Code and not an Anthropic product. It is built on the Claude Agent SDK ("AgentOS Powered by Claude").

## Documentation

Start at [docs/README.md](docs/README.md).

## License

Apache License 2.0. See [LICENSE](LICENSE).
