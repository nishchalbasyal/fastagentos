# AgentOS — Agent Experience

- **Status:** designed in Phase 1 (2026-12-14). **Not implemented.** Private experience is Phase 2 (M2.11). Export is Phase 4.
- **Decision record:** [ADR 0006](decisions/0006-private-and-community-experience-separation.md).

Agents improve through **instructions, skills, workflows, tools, memory and configuration**, never through training model weights. Improvements are concrete, reviewable text and configuration changes, backed by evidence from real work.

## 1. Two kinds of experience

| | Private experience | Community experience |
|---|---|---|
| Belongs to | the local user | anyone, once the user publishes it |
| Contents | project memory, task history, private conversations (transcripts), personal agent configurations, private evaluations, user preferences, local experience records | reusable agent instructions, roles, skills, workflows, tool configurations, evaluation benchmarks, verified improvements |
| Stored in | local PostgreSQL (class **P**) and `$AGENTOS_HOME` | agent versions (class **S**) → exported packages → AgentOS Hub |
| Leaves the machine | **never automatically.** Model inference sends the context an agent needs to the configured provider (see [SECURITY.md](SECURITY.md)). | only through two explicit user actions (§4) |

## 2. Data kinds and where they live

| Data | Privacy class | Storage | Can be exported? |
|---|---|---|---|
| Project goal, plans, tasks, discovery Q&A | P | `projects`, `project_plans`, `tasks`, `discovery_questions` | **No** |
| Session transcripts (conversations) | P | `$AGENTOS_HOME/sessions/*/claude/` | **No** |
| Repository contents, diffs, commits | P | the user's git repository | **No** |
| Evaluations, check results, human feedback | P | `evaluations`, `human_feedback` | **No.** Only aggregate benchmark scores of a *version* may be included, and only from the package's own benchmarks (§5). |
| Memory (facts, preferences) | P | `memory_entries` | **No** |
| Experience records | P | `experience_records` | **No** |
| Improvement proposals | P | `improvement_proposals` | **No.** Accepting one creates a version, below. |
| Agent identity and versions (instructions, skills, workflows, tool and permission declarations, resource defaults) | S | `agents`, `agent_versions`, `agent_skills` | **Yes**, after review (§4) |
| Package install / export / Hub cache metadata | M | `package_*`, `hub_package_cache` | contains no private content |

## 3. The improvement pipeline

```mermaid
flowchart LR
  T[Task outcome] --> E[Evaluation<br/>Feedback Agent]
  E --> R[experience_records<br/>private]
  R -->|repeated evidence| P[improvement_proposals<br/>private]
  P -->|benchmarks re-run| B{User reviews<br/>diff + evidence + scores}
  B -->|accept| V[new agent_versions row<br/>local, class S]
  B -->|reject| X[archived]
  V -->|optional, Phase 4| X1[export candidate]
  X1 -->|user reviews exact package contents| X2[publish to Hub]
```

1. **Record.** After every evaluation, the experience service writes an `experience_records` row: what the agent did, the verdict, the findings, and links to the evidence (evaluation id, commits, human feedback). Kinds:
   - `success_pattern`;
   - `failure`;
   - `lesson`;
   - `user_preference` (from explicit feedback).
2. **Distil.** Periodically (after N records per agent version, default 10, or on demand), the experience service looks for repeated patterns. Examples: the same `needs_changes` finding three times ("forgot to run type-check"), or a user preference repeated across tasks. It drafts an **improvement proposal**: a structured diff against the base version's instructions, skills, workflow or configuration, with a rationale and links to the supporting records. Drafting uses a model session (through the Session Manager, host-side, no tools, schema output). The input is the agent's own records, and the output is a proposal, never an applied change.
3. **Verify.** Before the user sees it, the proposal is tested. The package's evaluation benchmarks run against the base version and the proposed version, in containers, within a budget the user configured. A proposal that does not improve benchmark results, or that lowers them, is shown with that fact. It is not hidden, but it is not recommended.
4. **Review.** The user sees the diff, the evidence, and the before/after benchmark scores, then accepts or rejects. **Accepting creates a new immutable `agent_versions` row** with `source = improvement`, `parent_version_id` set, and a changelog entry generated from the rationale. Running sessions keep their version. New assignments use the new version once the user selects it for the project (or by default for new projects).
5. **Rollback.** Earlier versions are never deleted. The user can select any previous version.

## 4. From private to community: two explicit actions

Nothing becomes community experience without **two separate user actions**:
1. **Accept** an improvement, which makes a local version (above).
2. **Publish** it (Phase 4):
   1. The user chooses "Export" on a version.
   2. AgentOS builds the package **only from the export allowlist**.
   3. It runs the scanners.
   4. It shows the user the **exact files** that would be published.
   5. The user confirms (`package_exports.review_confirmed_at`).
   6. Then, and only then, it can be uploaded with the user's Hub token.

**Export allowlist** (everything else is excluded by construction, because the packages service never reads class-P tables, [SYSTEM_ARCHITECTURE.md §4](SYSTEM_ARCHITECTURE.md#4-module-layout-and-dependency-rules)):
- `agent_versions.instructions`, `definition`, `permissions`, `changelog`;
- `agent_skills` (name, description, content);
- workflow and evaluation benchmark files that are part of the version;
- manifest metadata the user enters at export (description, license, contributor name).

**Blocklist**, checked by scanners even though the allowlist should make it impossible. Any hit blocks the export until the user edits the content:
- secrets: high-entropy strings, known key formats (`sk-ant-…`, AWS keys, private key headers), `.env`-style assignments;
- absolute paths and the user's home or username;
- repository URLs or names from the user's projects;
- email addresses (other than the contributor field);
- verbatim fragments longer than 200 characters that match the user's repository files or session transcripts (fingerprint check).

## 5. What "verified improvement" means

An improvement is **verified** when its version's benchmark results are at least as good as the base version's, on the package's own evaluation benchmarks (shipped in `evaluations/`, run locally in containers). Private project outcomes motivate a proposal but are **not** published. Only the benchmark scores travel with the package: in its changelog, and, if the user opts in, as an evaluation report to the Hub. The Hub shows such reports with their provenance and never re-runs anything itself ([COMMUNITY_HUB_ARCHITECTURE.md §6](COMMUNITY_HUB_ARCHITECTURE.md#6-publish-flow-and-verification)).

## 6. Example (from the brief)

1. User A's Frontend Developer v1.2.0 receives `needs_changes` three times for missing accessibility attributes.
2. The experience service proposes a skill change: "add an accessibility checklist step before finishing". The evidence links the three evaluations.
3. The benchmarks rise from 7/10 to 9/10. User A accepts, which creates local v1.3.0.
4. User A exports v1.3.0. The package contains only instructions, skills, workflow, benchmarks, permissions and the changelog. User A reviews it and publishes.
5. User B pulls v1.3.0 from the Hub, reviews its declared permissions, and installs it. It becomes a new local version for User B. User A's projects, code and conversations never left User A's machine.
6. User B later improves it the same way and publishes v1.4.0 under their own namespace or as a contribution.

## 7. Private memory

- **Scopes:** `user` (preferences across projects), `project`, `agent`, `agent_instance`.
- **Writing:** the user writes memory in the UI. Agents propose memory through the agent API, as `source = agent`, shown in Activity. The system writes outcomes.
- **Reading:** agents read memory **only** through `/agent-api/v1/memory/search`, and only if their grant has `memory.read`. Results are limited to the grant's project and agent scopes. Retrieval is PostgreSQL full-text search (`tsvector`). Embeddings are a later decision.
- Memory is never exported.

## 8. Explicitly not done

- No model weight training or fine-tuning.
- No automatic sharing of anything. There is no telemetry.
- No blockchain, cryptocurrency or token mechanics.
- No cross-user learning except through packages the user chose to publish and other users chose to install.
