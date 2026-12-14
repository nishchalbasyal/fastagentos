# AgentOS Hub — Architecture and Integration Contract

- **Status:** future architecture (designed in Phase 1, 2026-12-14). **Nothing is built.** The Hub is Phase 3. AgentOS's Hub integration is Phase 4.
- **Decision record:** [ADR 0008](decisions/0008-community-distribution-via-hub.md).

## 1. Purpose and boundaries

AgentOS Hub is a community registry and website for agent packages, conceptually like Docker Hub.

**The Hub is not an execution environment.** It never runs agents, never runs package benchmarks, and never executes package content. Agents run only on users' computers, inside AgentOS ([ADR 0005](decisions/0005-local-agent-execution.md)).

**The Hub never receives private data.** It receives:
- package archives, built from the export allowlist and reviewed by the user ([AGENT_EXPERIENCE.md §4](AGENT_EXPERIENCE.md#4-from-private-to-community-two-explicit-actions));
- evaluation reports containing only benchmark scores and environment versions;
- account data that contributors choose to provide.

**AgentOS does not need the Hub.** Every local function works offline. The Hub only adds discovery and distribution (NFR-2).

## 2. Responsibilities

| Responsibility | Notes |
|---|---|
| Host public agent packages | immutable versions; archives in object storage |
| Discovery and search | by text, role, skill, keyword; sort by recency, downloads, evaluation score |
| Publishing | contributors publish versions to namespaces they own or maintain |
| Downloads | anonymous; served with the digest for verification |
| Versioning and changelogs | SemVer; changelog per version; yanking, never deleting |
| Evaluation results | benchmark reports submitted by AgentOS users, shown with provenance and counts |
| Verification status | static checks the Hub can do without executing anything (§6) |
| Contributors and community contributions | accounts, namespaces, membership, contribution history (versions published, reports submitted) |

## 3. Architecture

A **separate product in a separate repository**, with its own database and deployment. It shares only the package specification and this API contract with AgentOS.

```mermaid
flowchart LR
  subgraph Clients
    A1[AgentOS installs<br/>packages service]
    W[Browsers]
  end
  subgraph Hub[AgentOS Hub - Phase 3]
    API[Hub API /api/v1<br/>FastAPI]
    WEB[Hub web UI<br/>React + TS]
    VER[Static verification worker<br/>digest, schema, scans, NO execution]
    DB[(Hub PostgreSQL<br/>accounts, packages, versions,<br/>reports, audit)]
    OBJ[(Object storage<br/>package archives)]
  end
  A1 -- HTTPS --> API
  W -- HTTPS --> WEB --> API
  API --> DB
  API --> OBJ
  API --> VER --> DB
  VER --> OBJ
```

Recommended stack (to be confirmed at Phase 3 start):
- the same languages as AgentOS for contributor familiarity: Python + FastAPI, React + TypeScript, PostgreSQL;
- S3-compatible object storage for archives;
- a CDN for downloads.

Hosting is an open decision (§9).

**Hub data model (outline, not the local schema):**

| Table | Contents |
|---|---|
| `users` | contributor accounts (OAuth sign-in with a code host; no passwords stored) |
| `namespaces`, `namespace_members` | publisher names and roles (`owner`, `maintainer`) |
| `packages` | `namespace/name`, role, description, keywords, created_at |
| `package_versions` | version, digest, size, archive key, manifest snapshot, changelog, published_by, published_at, yanked + reason, verification status |
| `evaluation_reports` | version, benchmark, scores, AgentOS version, runtime version, model tier mapping, submitted_by, submitted_at |
| `api_tokens` | hashed personal access tokens with scopes and expiry |
| `audit_log` | publishes, yanks, membership changes, takedowns |

## 4. API contract (`/api/v1`)

This contract is shared between the Hub (server, Phase 3) and AgentOS (client, Phase 4). Within `v1`, changes are **additive only**. Breaking changes require `/api/v2`, and v1 is kept for at least 12 months after v2 ships.

**Conventions:**
- JSON over HTTPS, UTF-8.
- Timestamps are RFC 3339 UTC.
- Package ids are `{namespace}/{name}`.
- Errors use RFC 9457 `application/problem+json`, with `type`, `title`, `status`, `detail`, and `errors[]` for validation failures.
- Pagination is cursor-based: `?cursor=&page_size=` (≤ 100), with the response carrying `next_cursor`.
- Caching: `ETag` on every GET. Clients send `If-None-Match` and receive `304`. AgentOS stores `etag` in `hub_package_cache`.
- Rate limits return `429` with `Retry-After`.
- Auth: reads are anonymous. Writes use `Authorization: Bearer <personal access token>`, with scopes `publish:<namespace>` and `report:evaluations`. AgentOS keeps the token in the OS keychain, never in PostgreSQL.

| Method and path | Purpose | Auth |
|---|---|---|
| `GET /packages?q=&role=&skill=&keyword=&sort=&cursor=&page_size=` | search and list | none |
| `GET /packages/{ns}/{name}` | package detail | none |
| `GET /packages/{ns}/{name}/versions` | version list (yanked versions flagged) | none |
| `GET /packages/{ns}/{name}/versions/{version}` | version metadata, including the digest | none |
| `GET /packages/{ns}/{name}/versions/{version}/archive` | download (`application/gzip`), header `X-AgentOS-Package-Digest: <hex>` | none |
| `GET /packages/{ns}/{name}/versions/{version}/evaluations` | evaluation reports and aggregates | none |
| `POST /packages/{ns}/{name}/versions` | publish (multipart `archive`) | `publish:{ns}` |
| `POST /packages/{ns}/{name}/versions/{version}/yank` | yank, with `{"reason": "..."}` | `publish:{ns}` |
| `POST /packages/{ns}/{name}/versions/{version}/evaluations` | submit a benchmark report | `report:evaluations` |

**Example: version metadata**

```json
{
  "id": "agentos/frontend-developer",
  "version": "0.2.0",
  "digest_sha256": "9b1d…e4",
  "size_bytes": 18342,
  "published_at": "2027-03-02T10:15:00Z",
  "published_by": "alice",
  "yanked": false,
  "compatibility": {"agentos": ">=0.3.0 <0.4.0", "runtime": "claude-agent-sdk"},
  "verification": {"status": "static_checks_passed", "checked_at": "2027-03-02T10:15:40Z", "checks": ["digest", "schema", "forbidden_content", "license"]},
  "evaluations": {"reports": 14, "benchmarks": {"button-component": {"pass_rate": 0.93}}},
  "changelog": "## 0.2.0 — 2027-03-01\n- Accessibility checklist step …",
  "archive_url": "/api/v1/packages/agentos/frontend-developer/versions/0.2.0/archive"
}
```

**Example: publish response**, `201 Created`, with `Location: /api/v1/packages/alice/frontend-developer/versions/1.3.0`:

```json
{"id": "alice/frontend-developer", "version": "1.3.0", "digest_sha256": "…", "verification": {"status": "unverified"}}
```

**Publish errors:**
- `409` the version already exists (versions are immutable);
- `422` with `errors[]` for spec violations;
- `403` no publish scope for the namespace;
- `413` too large.

**Example: an evaluation report** (submitted by AgentOS after a local benchmark run the user opted into):

```json
{"benchmark": "button-component", "result": "pass", "checks": {"component_exists": "pass", "typecheck": "pass"},
 "review_criteria_met": 5, "review_criteria_total": 5, "agentos_version": "0.3.1",
 "runtime": "claude-agent-sdk 0.3.4", "model_tier": "default", "cost_usd": 0.41}
```

Reports contain **no** code, diffs, transcripts or project data. The benchmark fixture and task are already public in the package.

## 5. Namespaces and contributions

- A namespace is owned by one account or organisation. Owners add maintainers.
- `agentos/` is reserved for packages maintained by the project.
- **Contributing improvements:**
  - publish a new version to a namespace you own (a fork, e.g. `bob/frontend-developer`, with `forked_from` recorded);
  - or, as a maintainer of the original namespace, publish there.

  Contribution history is derived from published versions and submitted reports.
- **Ratings** (Phase 3, later) are tied to accounts. One rating per account per package. They are displayed separately from benchmark evidence.

## 6. Publish flow and verification

```mermaid
sequenceDiagram
  participant U as User (AgentOS)
  participant L as AgentOS packages service
  participant H as Hub API
  participant V as Static verifier
  U->>L: Export version (review exact files) → confirm
  L->>L: allowlist build, scans, CHECKSUMS, digest, archive
  U->>L: Publish (token from OS keychain)
  L->>H: POST /versions (archive)
  H->>H: auth, size, namespace, version uniqueness
  H-->>L: 201 unverified
  H->>V: verify(version)
  V->>V: extract safely → recompute digest → schema → forbidden-content scan → license check
  V-->>H: static_checks_passed | static_checks_failed (with reasons)
  L->>H: POST /evaluations (optional, the user's local benchmark results)
```

**Verification states:** `unverified → static_checks_passed | static_checks_failed`. Later, `reviewed` is added by a human maintainer. **Nothing is executed on the Hub.** Benchmarks are run by users in their own AgentOS, in containers, and reported with provenance. The Hub shows "N reports from M users", never "verified by running".

## 7. AgentOS integration (Phase 4)

| Capability | Local component | Flow |
|---|---|---|
| Browse and search | packages service → Hub API; results cached in `hub_package_cache` with `ETag` | read-only, anonymous |
| Pull and install | packages service | download → compare `X-AgentOS-Package-Digest` with the metadata digest → full local validation ([AGENT_PACKAGE_SPEC.md §15](AGENT_PACKAGE_SPEC.md#15-installation-validation)) → permission review → install → new `agent_versions` row |
| Update | packages service | check `versions` (ETag) → show the changelog and the permission diff → install as a new version. The old one stays. |
| Roll back | packages service, MultiAgent Manager | re-select the previous version ([AGENT_PACKAGE_SPEC.md §16](AGENT_PACKAGE_SPEC.md#16-rollback)) |
| Publish | packages service | export (§6) → upload with the token → record `package_exports` |
| Report evaluations | experience service, packages service | the user opts in per run or globally. Scores only. |
| Sync metadata | packages service | periodic, at most daily, and only for installed packages, unless the user browses |

**Offline behaviour.** If the Hub is unreachable, AgentOS shows "Hub unavailable", and every local function, installed package and rollback continues to work. AgentOS never auto-updates packages; the user initiates every install and update.

**Security on the client side:**
- the Hub's word is never trusted for integrity (the digest is checked locally against `CHECKSUMS`);
- permission diffs are always shown;
- packages from the Hub are untrusted until the user reviews them;
- installs are blocked if they declare `docker`, `host_commands` or `secrets` in v1alpha1.

## 8. Hub security

- **Tokens:** personal access tokens are hashed at rest, scoped to namespaces, and expire. Tokens can be revoked.
- **Uploads:** size-limited, extracted in a sandboxed worker with no network, never executed, and malware-scanned.
- **Abuse:**
  - takedown process with an audit trail;
  - yank by maintainers;
  - forced removal only for legal or security reasons, recorded publicly as "removed";
  - typosquatting checks on new package names.
- **Privacy:** no telemetry from AgentOS clients. Download counts are aggregated server-side only.

## 9. Open decisions

1. **Package signing:** Sigstore (keyless, OIDC identity) versus minisign/ed25519 (contributor keys). This affects the `v1` package spec.
2. **Hosting and operator** of the public Hub, and its funding.
3. **Final product name.** "AgentOS" collides with several existing open-source projects.
4. **A Hub-operated benchmark runner.** Executing community packages on Hub infrastructure would conflict with "the Hub is not an execution environment" unless it were a clearly separate, opt-in verification service. It is not planned.
5. **Moderation policy** and terms of use for published packages.
6. **Whether ratings ship in Phase 3** or after.

## 10. Implementation status

Nothing is implemented. The package format it serves is specified in [AGENT_PACKAGE_SPEC.md](AGENT_PACKAGE_SPEC.md), with a reference example verified locally.
