# agent_templates — built-in agent packages

Each folder is one agent package in the [AgentOS package format](../docs/AGENT_PACKAGE_SPEC.md). AgentOS installs these as built-in Specialists.

- `frontend-developer/`: the reference example for the specification. Its checksums are verified by `scripts/verify-foundation.sh`.
- `frontend-developer-v1alpha2/`: an example of v1alpha2 capabilities, runtime lists and workflow applicability.

## Starter Specialists

These v1alpha2 packages are the starter library. Each declares capabilities from
the curated vocabulary in `backend/agentos/services/packages/capabilities.py`,
ships engineering skills in the Agent Skills format and has a default workflow.

| Package | Role | Capabilities | Skills |
|---|---|---|---|
| `backend-developer/` | Backend Developer | `backend`, `api-design`, `python`, `database` | `discovery`, `specification`, `task-breakdown`, `tdd`, `debugging` |
| `qa-engineer/` | QA Engineer | `testing`, `debugging` | `tdd`, `debugging` |
| `technical-writer/` | Technical Writer | `documentation` | `discovery`, `specification`, `documentation` |
| `code-reviewer/` | Code Reviewer | `code-review`, `security`, `performance`, `architecture` | `review`, `debugging` |

The engineering skills together cover discovery, specification, task breakdown,
TDD, review, debugging and documentation. A package is checked and installed by
`tests/unit/services/packages/test_starter_specialists.py`.
