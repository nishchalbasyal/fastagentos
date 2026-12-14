# 0006. Private and community experience are separated by construction

- Status: Accepted
- Date: 2026-12-14

## Context

Agents should get better through use, and users should be able to share improved agents. Private data (project memory, task history, conversations, evaluations, preferences) must never be shared automatically. The brief requires keeping private local experience separate from community package metadata, and rules out weight training and blockchain.

## Decision

- Every table has a **privacy class**: P private, S shareable after review, M sync metadata ([DATABASE_SCHEMA.md §1](../DATABASE_SCHEMA.md#1-conventions)).
- Improvements are **text and configuration diffs** to agent versions (instructions, skills, workflows, tools, permissions, resources), derived from private evidence and verified on the package's own benchmarks.
- **Private → community requires two explicit user actions:**
  1. accept an improvement (a new local version);
  2. publish (export review + upload).
- **Exports are built from an allowlist.** The packages service is forbidden by dependency rules from reading P tables. Secret, path and fingerprint scanners act as a second line.
- The Hub never receives private evidence. It receives only the reviewed package and, if the user opts in, benchmark score reports. The Hub never executes packages ([ADR 0008](0008-community-distribution-via-hub.md)).

## Consequences

- The privacy guarantee does not depend on remembering to filter. Private data is unreachable from the export code path.
- Some useful context (why an improvement was made) stays private. The changelog carries a user-edited rationale instead.
- Benchmarks become first-class package content, so that improvements can be verified without private data.

## Alternatives considered

- **Sharing anonymised private experience.** Rejected: anonymisation of code and conversations is unreliable.
- **Automatic publishing of improvements.** Rejected: it violates "never share automatically".
- **Fine-tuning on experience.** Out of scope by the brief.
