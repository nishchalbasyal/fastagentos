# 0016. Capability-based Workforce and optional workflows

- Status: Accepted
- Date: 2026-12-16
- Extends: [0009](0009-five-core-pillars.md) (supersedes nothing)

## Context

[ADR 0009](0009-five-core-pillars.md) made Specialists data-defined: a new role is a package, not code. That holds. But the M2.3 MultiAgent Manager matches work to Specialists by **one role slug**:
- one Agent version per role on a Project;
- every package must have a default workflow;
- `compatibility.runtime` accepts only `claude-agent-sdk`.

The owner wants a dynamic Workforce:
- the Master Agent plans a Project;
- it states what expertise each Task needs;
- AgentOS recruits whichever installed Specialists cover it;
- a website, an email automation and a data pipeline get different teams from the same Workforce.

Methodology (discovery, TDD, review, debugging, documentation) must be selectable per Task, not hard-coded.

The word "capability" is already close to two different ideas. Keeping them apart is part of this decision:
- what a Specialist **knows how to do**;
- what a Session **is allowed to do**.

## Decision

1. **Capability** is a tag naming a skill a Specialist declares and a Task requires, for example `react`, `api-design`, `testing`.
   - Capabilities come from one small, curated, flat vocabulary that ships with AgentOS: no hierarchy, no ontology.
   - A package may use a tag outside the vocabulary. Installation accepts it with a warning.
2. **Tool permission** is different: an action a Session may perform (`fs.write`, `shell.exec`).
   - It stays in `permissions.yaml` and execution grants ([ADR 0015](0015-provider-neutral-gateway-and-runner-images.md)).
   - A capability never grants a permission.
3. **Agent package format `agentos/package/v1alpha2`:**
   - `capabilities`: a list of tags, required in v1alpha2.
   - `compatibility.runtimes`: a list of Agent runtimes. It replaces the single `compatibility.runtime`.
   - `workflows.default` becomes optional.
   - A workflow may declare `applies_to`: the capabilities or task kinds it fits.
   - `role` stays, as a human-readable label and a grouping key.
   - v1alpha1 packages still install: their role is read as their only capability, and their single runtime as a one-item list.
4. **Planning** (Master Agent, M2.6). The model proposes Tasks with:
   - required capabilities;
   - acceptance criteria;
   - dependencies;
   - a suggested workflow;
   - a reviewer capability.

   **Code validates** ([ADR 0004](0004-deterministic-orchestration.md)):
   - the dependency graph has no cycles;
   - capabilities are known, or flagged;
   - budgets fit;
   - write paths are allowed.
5. **Recruitment** (MultiAgent Manager). Candidates are installed, enabled Agent versions whose capabilities cover a Task's required capabilities.
   - **Ranking is deterministic:**
     1. coverage;
     2. evaluation history (Feedback Agent verdicts);
     3. Model tier cost;
     4. newest version.
   - **The Roster is chosen per Task**, so several versions of one role may be active in a Project.
   - **A capability no Specialist covers is a gap.** It is shown to the user at plan approval, never silently dropped.
6. **Workflows are package content, selected per Task.** Today a workflow is structured instructions plus required checks. A step-by-step workflow engine is a later improvement, not part of this decision.
7. **Specialists never control the platform.** Delegation, assignment and state changes stay in Pillar code.

## Consequences

- A new kind of Project needs new packages, not new code. A missing capability is visible as a gap.
- The MultiAgent Manager's roster and assignment change from "one version per role" to "Roster per Task". Existing M2.3 behaviour stays valid for v1alpha1 packages.
- The vocabulary needs curation. Too many synonyms ("react", "reactjs") would weaken matching. Unknown-tag warnings and review of package pull requests keep it in check.
- Package validation, `AGENT_PACKAGE_SPEC.md` and the reference package move to v1alpha2 in M2.5.1. Matching ships with the Master Agent in M2.6.
- A starter library of capability-tagged Specialists and engineering skills (M2.6s) becomes useful immediately, and is good work for outside contributors, because it is text, not code.

## Alternatives considered

- **Keep matching by role slug only.** Rejected: it forces one fixed team shape and cannot express "needs React and accessibility".
- **A hierarchical capability ontology** (for example `frontend.react.hooks`). Rejected for now: high curation cost, little gain at this Workforce size.
- **Embedding-based semantic matching** of Task text against package text. Rejected: not deterministic, hard to explain at plan approval, and against [ADR 0004](0004-deterministic-orchestration.md).
- **Calling tool permissions "capabilities"** (as some agent frameworks do). Rejected: it blurs what an agent can do with what it may do, which is a security boundary.
- **Mandatory workflows.** Rejected: many Tasks are better served by instructions plus checks. A workflow is chosen when it fits.
