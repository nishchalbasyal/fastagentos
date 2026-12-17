# AgentOS Agent Package Specification — `agentos/package/v1alpha2`

- **Status:** v1alpha2 is the current package format. The validator and local installer accept v1alpha2 and retain v1alpha1 compatibility. The v1alpha1 example [`agent_templates/frontend-developer/`](../agent_templates/frontend-developer/manifest.yaml) remains unchanged; [`agent_templates/frontend-developer-v1alpha2/`](../agent_templates/frontend-developer-v1alpha2/manifest.yaml) demonstrates v1alpha2. Export and Hub flows remain planned.
- **Decision record:** [ADR 0007](decisions/0007-agent-package-format.md).

## 1. Principles

1. **Portable.** A package is a directory (or a deterministic archive of one) of YAML, Markdown and fixture files. It does not depend on the AgentOS database schema, the runtime version or the machine.
2. **Declarative.** A package contains prompts, skills, workflows, benchmarks and permission declarations. It contains **no executable code that AgentOS runs on the host**. Fixture files for benchmarks are only ever used inside containers.
3. **Least privilege, declared.** A package declares the *most* it may ever be granted. The user's policies can only narrow that.
4. **Verifiable.** Every file is covered by SHA-256 checksums, and the package digest identifies the exact content.
5. **Private data never inside.** A package must not contain credentials, private project files, private memory, conversations or evaluations of private work (§11).

## 2. Layout

```text
<name>/
  manifest.yaml          identity, version, compatibility, contents     (required)
  agent.yaml             the agent definition                           (required)
  permissions.yaml       the permission declaration                     (required)
  instructions/          Markdown prompt files                          (required: ≥ 1)
  skills/<skill>/SKILL.md   skills (Agent Skills format)                (optional)
  workflows/<name>.yaml  step sequences                                 (optional)
  evaluations/<bench>/   benchmark.yaml + fixture/                      (recommended; needed for "verified")
  CHANGELOG.md           human-readable changes per version             (required)
  LICENSE                license text matching manifest `license`       (required)
  CHECKSUMS              SHA-256 of every other file                    (required)
```

## 3. `manifest.yaml`

| Field | Type | Required | Rules |
|---|---|---|---|
| `apiVersion` | string | yes | `agentos/package/v1alpha1` or `agentos/package/v1alpha2` |
| `kind` | string | yes | `AgentPackage` |
| `id` | string | yes | `<namespace>/<name>`. Lowercase `[a-z0-9-]`, each part 2–64 characters. The namespace is the publisher on the Hub. Built-ins use `agentos`. |
| `name` | string | yes | display name, ≤ 80 characters |
| `version` | string | yes | SemVer 2.0.0. Immutable once published. |
| `role` | string | yes | grouping key and human-readable label, e.g. `frontend-developer`; v1alpha1 also uses it as the legacy capability |
| `capabilities` | list[string] | v1alpha2 | required list of Capability tags. Tags outside the curated vocabulary are accepted with a warning. |
| `description` | string | yes | ≤ 1000 characters |
| `keywords` | list[string] | no | ≤ 20; used for Hub search |
| `license` | string | yes | SPDX identifier, e.g. `Apache-2.0`; must match `LICENSE` |
| `contributors` | list | yes | each `{name, role: author or contributor, handle?}`. No email addresses in v1alpha1. |
| `compatibility.agentos` | string | yes | SemVer range of AgentOS versions |
| `compatibility.runtime` | string | v1alpha1 | `claude-agent-sdk`; converted to a one-item `compatibility.runtimes` list when loaded |
| `compatibility.runtimes` | list[string] | v1alpha2 | required list of Agent runtimes, currently `claude-agent-sdk` |
| `compatibility.runtime_version` | string | no | SemVer range |
| `compatibility.container_platforms` | list | no | e.g. `linux/arm64`, `linux/amd64` |
| `contents` | map | yes | paths of `agent`, `permissions`, `instructions[]`, `skills[]`, `workflows[]`, `evaluations[]`, `changelog`, `license_file`. Every listed item must exist; unlisted files other than `CHECKSUMS` and fixtures are rejected. |

Deliberately **not** in the manifest:
- **integrity hashes:** these are in `CHECKSUMS`, because a file cannot contain its own hash;
- **verification status:** this is assigned by the Hub (§14). A package cannot vouch for itself.

## 4. `agent.yaml`

| Field | Type | Required | Rules |
|---|---|---|---|
| `apiVersion`, `kind` | string | yes | `agentos/package/v1alpha1` or `agentos/package/v1alpha2`, `AgentDefinition`; v1alpha1 packages require v1alpha1 documents, while v1alpha2 packages accept either |
| `role`, `display_name` | string | yes | `role` equals the manifest's |
| `instructions` | path | yes | the main system prompt file |
| `model.tier` | string | yes | `fast`, `default` or `deep`. Local settings map tiers to concrete model ids, so packages never hard-code model names. |
| `tools.required`, `tools.optional` | list[string] | yes | SDK tool names (`Read`, `Edit`, `Write`, `Glob`, `Grep`, `Bash`, …). Each must also be allowed by `permissions.yaml`. |
| `resources` | map | yes | `cpu`, `memory_mb`, `disk_mb`, `gpu` (`none`, `optional` or `required`; default `none`), `timeout_s`. These are defaults; local policy caps them. |
| `limits` | map | yes | `max_turns`, `default_budget_usd` |
| `skills` | list[string] | no | names under `skills/` |
| `workflows.default` | string | v1alpha1: yes; v1alpha2: no | a workflow name |

## 5. `permissions.yaml`

This is the upper bound of what the agent may be granted. The effective grant is `declaration ∩ role policy ∩ project policy ∩ task grant` ([ISOLATION_ARCHITECTURE.md §6](ISOLATION_ARCHITECTURE.md#6-execution-grants)).

| Field | Type | Meaning |
|---|---|---|
| `apiVersion` | string | `agentos/package/v1alpha1` or `agentos/package/v1alpha2`; v1alpha1 packages require v1alpha1 documents, while v1alpha2 packages accept either |
| `kind` | string | `PermissionDeclaration` |
| `filesystem.read` / `write` / `delete` | list | symbolic scopes: `workspace`, `task_write_paths`. Never absolute paths. |
| `shell.exec` | bool | may have a shell (`Bash`) |
| `shell.denied_commands` | list[string] | command patterns always denied (become scoped deny rules such as `Bash(git *)`) |
| `network.egress` | list | domains always needed (each still needs user approval at first use) |
| `network.optional_egress` | list of `{domain, reason}` | domains that may be requested |
| `devices` | list | `camera`, `microphone`, `usb`, `gpu`. Each needs approval and platform support. |
| `docker`, `host_commands` | bool | must be `false` in v1alpha1. Installation rejects `true`. |
| `secrets` | list of `{name, domain, reason}` | named secrets the gateway may inject. v1: must be empty. |
| `approval_required` | list | operation kinds that always need a human, e.g. `dependency.add` |

At install time, the user sees this declaration as a **permission summary**. For an update, they see a **diff** against the installed version.

## 6. Instructions

Markdown files under `instructions/`. They are prompts and are treated as untrusted text: they cannot change AgentOS behaviour beyond what the agent's grant allows. They must not reference absolute paths, specific users or private projects.

## 7. Skills

Each skill lives in `skills/<name>/SKILL.md` and uses the Agent Skills format: YAML frontmatter with `name` and `description`, then Markdown instructions. This keeps skills portable to other tools that read the same format. A skill may include extra Markdown or text reference files in its folder. Scripts in skills are allowed only as documentation in v1alpha1; they are not executed by AgentOS on the host.

## 8. Workflows

A workflow is `workflows/<name>.yaml` with `apiVersion`, `kind: Workflow`, `name` and `description`, plus an ordered list of `steps`. v1alpha1 packages require v1alpha1 workflows and do not support `applies_to`; v1alpha2 packages accept either workflow version, and v1alpha2 workflows may use `applies_to` to list the capabilities or task kinds they fit. Each step has these fields:
- `id`: required;
- `instruction`: required;
- `report_progress`: bool. When true, the agent calls `report_progress` after the step, which supports checkpoint and resume;
- `checks`: optional, symbolic names (`typecheck`, `lint`, `test`) resolved against the project's detected commands.

## 9. Evaluation benchmarks

A benchmark is `evaluations/<bench>/benchmark.yaml` (`kind: EvaluationBenchmark`) plus an optional `fixture/` directory, which is the starting repository. Its `apiVersion` may be `agentos/package/v1alpha1` or `agentos/package/v1alpha2`; v1alpha1 packages require v1alpha1 documents, while v1alpha2 packages accept either. Its fields:
- `task`: `title`, `description`, `acceptance_criteria[]`, `write_paths[]`;
- `checks[]`: each `{name, command, egress?}`. They run in a Feedback check container; `egress` must be within the package's `optional_egress`;
- `review`: whether the Feedback Agent also judges the criteria;
- `scoring`;
- `budget_usd`.

Benchmarks are how improvements are **verified** ([AGENT_EXPERIENCE.md §5](AGENT_EXPERIENCE.md#5-what-verified-improvement-means)). Fixtures must be synthetic: never copied from a private project.

## 10. Integrity

- **`CHECKSUMS`** lists every file except itself, one per line, in `shasum -a 256` format (`<64 hex>  <relative/path>`). Paths use `/`, are sorted bytewise (`LC_ALL=C`) and are relative to the package root.
- **Package digest** = SHA-256 of the `CHECKSUMS` file's bytes. The digest identifies the exact content. It is stored in `package_installations.digest_sha256`, and the Hub records it per version.
- Anyone can verify a package with standard tools: `cd <name> && shasum -a 256 -c CHECKSUMS`. This is exactly what `verify-foundation.sh` runs on the example.
- **Archive format:** `<name>-<version>.agentpkg.tar.gz`, a gzip-compressed tar with a single top-level directory `<name>/`. Entries are sorted, `mtime=0`, `uid=gid=0`, mode `0644` for files and `0755` for directories. Only regular files and directories are allowed. Deterministic output means re-packing the same content gives the same archive.
- **Signatures:** not in v1alpha1. A signing scheme (e.g. Sigstore or minisign) is an open decision for Phase 3 ([COMMUNITY_HUB_ARCHITECTURE.md §9](COMMUNITY_HUB_ARCHITECTURE.md#9-open-decisions)).

## 11. Forbidden content

Installers and exporters reject a package that contains any of these:
- credentials or secrets of any kind: API keys, tokens, private keys, passwords, `.env` files;
- private project files, repository contents, diffs or commit data from a user's projects;
- private conversations or transcripts, memory entries, experience records, or evaluations of private work;
- absolute filesystem paths, usernames, home directories, email addresses (outside `contributors`);
- symlinks, hard links, device files, or paths containing `..` or starting with `/`;
- executable files intended to run on the host. The executable bit is stripped on install.

Size limits for v1alpha1: archive ≤ 10 MiB, ≤ 500 files, each file ≤ 2 MiB.

## 12. Versioning and changelog

- SemVer 2.0.0. Increment:
  - **major** for changes that alter permissions upward, remove skills or workflows, or change the role;
  - **minor** for new skills, workflows or benchmarks, or instruction improvements;
  - **patch** for wording fixes.
- Published versions are immutable. A mistake is fixed by a new version, and the bad one is **yanked** (hidden from new installs, still downloadable for existing users).
- `CHANGELOG.md` has a section per version with its date and benchmark results where available. A version missing from the changelog is rejected.

## 13. Compatibility

- `compatibility.agentos` must include the running AgentOS version, or the install is refused with the range shown.
- `compatibility.runtime` (v1alpha1) or every entry in `compatibility.runtimes` (v1alpha2) must name a runtime AgentOS supports.
- `apiVersion` must be one this AgentOS understands. v1alpha1 remains accepted and is normalized during validation: `role` becomes the sole `capabilities` entry, and `compatibility.runtime` becomes a one-item `compatibility.runtimes` list. v1alpha2 requires `capabilities` and `compatibility.runtimes`; its `role` is a label/grouping key. Unknown capability tags are accepted with a warning. Every format change gets a migration note in this document.

## 14. Verification status

Verification status is **Hub-assigned metadata**, never part of the package:
- `unverified`: published, not yet checked;
- `static_checks_passed`: the Hub re-computed the digest, validated the schema, scanned for forbidden content and checked the license. **The Hub never executes packages or benchmarks.**
- `static_checks_failed`;
- `reviewed`: a human maintainer reviewed it (later).

Benchmark evidence is separate: users' AgentOS installations run benchmarks locally and may submit score reports, which the Hub shows with their provenance ([COMMUNITY_HUB_ARCHITECTURE.md §6](COMMUNITY_HUB_ARCHITECTURE.md#6-publish-flow-and-verification)).

AgentOS stores the status the Hub reported at download time (`package_installations.hub_verification`). It always re-verifies checksums itself; it never trusts the Hub's word for integrity.

## 15. Installation validation

Planned (Phase 2 for built-ins and files; Phase 4 for the Hub). In order, failing closed:
1. Size, file-count and file-type limits. No symlinks, no special files.
2. Path safety: no absolute paths, no `..`. Extract into a fresh temporary directory.
3. `CHECKSUMS`: every file is listed and matches, and nothing is unlisted. Compute the digest.
4. If installing from the Hub: the digest equals the digest the Hub API reports for that version.
5. Schema validation of `manifest.yaml`, `agent.yaml`, `permissions.yaml`, workflows and benchmarks. Check `docker: false`, `host_commands: false`, empty `secrets`.
6. Compatibility check (§13).
7. Forbidden-content scan (§11).
8. **Permission review.** The user sees the declaration, or the diff against the installed version, and confirms.
9. Copy to `$AGENTOS_HOME/packages/<namespace>/<name>/<version>/` (read-only). Record `package_installations`. The MultiAgent Manager registers a **new** `agent_versions` row.

## 16. Rollback

Installing never deletes earlier versions. A rollback re-selects a previous `agent_versions` row for new assignments, and marks the newer installation `rolled_back`. Running sessions finish on the version they started with.

## 17. Independence from the database

Packages contain only files described here. The mapping to `agents`, `agent_versions` and `agent_skills` is done by the packages service and the MultiAgent Manager. It can change between AgentOS releases without changing the package format.

## 18. Export

Export builds a package from one `agent_versions` row using the allowlist in [AGENT_EXPERIENCE.md §4](AGENT_EXPERIENCE.md#4-from-private-to-community-two-explicit-actions). It then runs the §11 scan, generates `CHECKSUMS` and the archive, and shows the user the exact file list before anything can be published.

## 19. Reference example

[`agent_templates/frontend-developer/`](../agent_templates/frontend-developer/manifest.yaml) is the v1alpha1 compatibility example, with one skill, one workflow, one benchmark with a fixture, permissions, a changelog, a license and checksums. [`agent_templates/frontend-developer-v1alpha2/`](../agent_templates/frontend-developer-v1alpha2/manifest.yaml) demonstrates required capabilities and runtimes, an optional agent default workflow and workflow `applies_to`.

## 20. Migration note: v1alpha2 and v1alpha1 compatibility

[ADR 0016](decisions/0016-capability-based-workforce.md) accepts `agentos/package/v1alpha2`. The package validator and installer support both versions. v1alpha1 input remains unchanged and is normalized at validation time: its role is the only capability and its runtime becomes a one-item runtimes list.

Changes from v1alpha1:

| Field | v1alpha1 | v1alpha2 |
|---|---|---|
| `capabilities` | absent; normalized to `[role]` | required, non-empty list of unique, non-blank **Capability** tags from the AgentOS vocabulary. An unknown tag is accepted with a warning. |
| `compatibility.runtime` | required `claude-agent-sdk`; normalized to `[runtime]` | required list of **Agent runtimes** ([ADR 0014](decisions/0014-model-providers-and-agent-runtimes.md)) |
| agent `workflows.default` | required | optional |
| workflow `applies_to` | forbidden | optional list of capabilities or task kinds the workflow fits |
| `role` | the sole legacy capability | a human-readable label and grouping key; matching uses capabilities |

Capabilities (what a Specialist can do) never grant tool permissions (what a Session may do). Those stay in `permissions.yaml`.
