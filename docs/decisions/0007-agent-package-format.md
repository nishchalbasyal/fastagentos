# 0007. Directory-based agent package with SHA-256 CHECKSUMS

- Status: Accepted
- Date: 2026-12-14

## Context

Agents must be portable between AgentOS installations and distributable through the future Hub. The brief lists the required contents:
- id, name, role, description;
- instructions, skills, tool requirements and permission declarations;
- workflows and evaluation benchmarks;
- compatibility, version, changelog, contributors, license;
- integrity hash and verification status.

The format must be independent of the local database schema and must never contain private data.

## Decision

- A package is a directory with `manifest.yaml`, `agent.yaml`, `permissions.yaml`, `instructions/`, `skills/<name>/SKILL.md` (Agent Skills format), `workflows/`, `evaluations/`, `CHANGELOG.md`, `LICENSE` and `CHECKSUMS` ([AGENT_PACKAGE_SPEC.md](../AGENT_PACKAGE_SPEC.md)). The API version is `agentos/package/v1alpha1`.
- Integrity: `CHECKSUMS` in standard `shasum -a 256` format covers every other file. **The package digest = SHA-256 of `CHECKSUMS`.** It is verifiable with standard tools and needs no AgentOS code.
- The archive is a deterministic `<name>-<version>.agentpkg.tar.gz`.
- Verification status is **Hub-assigned metadata**, not package content.
- Packages are declarative. Nothing in them runs on the host. Model names are abstract tiers. Permissions are an upper bound that local policy can only narrow.
- The reference example `agent_templates/frontend-developer/` is verified by `scripts/verify-foundation.sh` (checksums, an exact file listing, YAML parsing, required manifest keys).

## Consequences

- Packages are diffable and reviewable in any git host or editor.
- No signatures in v1alpha1. Integrity protects against corruption and mismatch, but not against a malicious publisher. Signing is an open decision for Phase 3.
- Tooling (validator, installer, exporter) still needs to be written. The format was chosen so that the first validator is small.

## Alternatives considered

- **A single JSON or YAML file.** Rejected: skills and benchmarks with fixtures are naturally multi-file, and Markdown prompts read badly inside YAML strings.
- **OCI artifacts.** Interesting for registry reuse, but heavy for users and Hub v1. Can be revisited for Hub storage without changing the directory format.
- **Python wheels or npm packages.** Rejected: they imply executable code and ecosystem-specific tooling.
- **Hash inside the manifest.** Rejected: self-reference. `CHECKSUMS` plus the digest solves it.
