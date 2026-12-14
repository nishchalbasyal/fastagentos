# 0008. Separate AgentOS Hub with a versioned REST contract

- Status: Accepted (future; the Hub is built in Phase 3)
- Date: 2026-12-14

## Context

Users should be able to publish improved agents and pull community agents, as with Docker Hub. The brief's constraints:
- the Hub is a separate product;
- it is not the execution environment;
- it must not be built in Phase 1;
- AgentOS must remain useful without it.

## Decision

- **The Hub is a separate repository, deployment and database.** It shares two artifacts with AgentOS: the package specification ([ADR 0007](0007-agent-package-format.md)) and the REST contract `/api/v1` ([COMMUNITY_HUB_ARCHITECTURE.md §4](../COMMUNITY_HUB_ARCHITECTURE.md#4-api-contract-apiv1)).
- **Reads are anonymous.** Publishing, yanking and evaluation reports use scoped personal access tokens. AgentOS keeps them in the OS keychain.
- **The Hub never executes packages.** Its verification is static: digest, schema, forbidden-content scan, license. Benchmark results come from users' local AgentOS runs, reported with provenance.
- **Published versions are immutable.** Mistakes are handled by yanking, never by deleting.
- **AgentOS always re-verifies integrity locally**, and always shows permission diffs. It never auto-installs or auto-updates.
- **Local database separation.** The local database stores only Hub *sync metadata* (`hub_package_cache`) and installation and export records. Accounts and hosted data live only in the Hub's database.

## Consequences

- AgentOS stays fully functional offline. The Hub can be built, hosted or forked independently.
- Without Hub-side execution, "verified" means static checks plus community-reported benchmark evidence, not a Hub-run guarantee. Hub-run verification is an open decision.
- An API compatibility policy is needed from day one: additive changes within `v1`, and at least 12 months of overlap after `v2`.

## Alternatives considered

- **A git-repository-based registry (packages as PRs to one repo).** Simple to start, but weak for search, namespaces, tokens, yanking and download integrity.
- **OCI registry reuse.** Possible later for storage. It does not provide discovery, evaluation reports or contributor features.
- **Running benchmarks on the Hub.** Conflicts with "the Hub is not the execution environment". Recorded as an open decision.
