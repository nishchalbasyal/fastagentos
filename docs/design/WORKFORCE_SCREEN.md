# Design reference: Workforce screen

- **Source:** the owner's design idea, received 2026-12-14 as a screenshot in the conversation.
- **Image:** not saved in the repository yet. It was shared without a file on disk. Save it as `docs/design/workforce-concept.png`.
- **Status:** design direction for M2.9. Nothing is built, and every value in the image is sample data.

## 1. What the screen shows

- **Header:**
  - breadcrumb "05 / Workforce";
  - the line "Manage reusable specialists. The MultiAgent Manager recruits them automatically for each project.";
  - a **Browse library** button.
- **Three stats:**
  - Local specialists **5**, "installed from local packages";
  - In use **2**, "frontend and backend";
  - Ready to recruit **2**, "DevOps and AI Engineer".
- **"Reusable agents" table,** with search and an Availability filter. Columns:
  - Agent (name and discipline);
  - Skills;
  - Version;
  - Availability (In use, Reserved, Available);
  - Assignment (for example `AT-03 · Dashboard shell`);
  - Execution (Running, Queued, Complete, Ready).

  Sample rows:

  | Agent | Version | Skills | Availability | Assignment | Execution |
  |---|---|---|---|---|---|
  | Frontend Developer | 1.8.2 | React, TypeScript | In use | AT-03 · Dashboard shell | Running |
  | Backend Developer | 2.1.0 | Node.js, PostgreSQL | In use | AT-04 · API contract | Running |
  | QA Engineer | 1.4.0 | Playwright, Vitest | Reserved | AT-07 · Smoke tests | Queued |
  | DevOps Engineer | 1.6.1 | Docker, Git | Available | AT-02 · Bootstrap | Complete |
  | AI Engineer | 1.3.0 | Python, evaluation | Available | none | Ready |

- **Footer card:** "Five core agents are always part of project orchestration. Master Agent, Session Manager, Feedback Agent, MultiAgent Manager, and Repo Manager coordinate concurrently. They are not imported or manually arranged."

The separation matches the architecture. Specialists are packages that are installed and recruited. The five pillars are built into the code, not packages ([ADR 0009](../decisions/0009-five-core-pillars.md)).

## 2. Where each element's data comes from

All of it comes from `MultiAgentManager.workforce_view` ([CORE_PILLARS.md §8](../CORE_PILLARS.md#8-multiagent-manager)), which reads tables owned by the MultiAgent Manager plus read-only queries on other owners' tables.

| Element | Source |
|---|---|
| Local specialists | `agent_versions` with `status = active`, counted per agent (`agents`) |
| In use | agents with at least one `agent_instances.status = working` |
| Ready to recruit | installed agents with no `working` instance |
| Version | the `agent_versions` row the newest instance uses (or the latest active one) |
| Skills | `agent_skills` |
| Availability: In use | an instance is `working` |
| Availability: Reserved | an instance has a `resource_allocations` row in `queued` or `reserved` (admission) |
| Availability: Available | neither of the above |
| Assignment | the instance's current or last task (`tasks`) |
| Execution | the latest session or task status (Running, Queued, Complete); Ready when there is no assignment |

## 3. Differences from the current documents

| # | Mockup | Documents today | Proposed handling |
|---|---|---|---|
| W1 | One row per agent with a single assignment | One agent version can have **several instances**: one per project, or more than one in a project (one task per instance) | Show an instance count, and expand a row to list its instances with project and task |
| W2 | No project or cost column | PRD: Workforce answers "which agents are on which project, and what are they doing **and costing**?" | Add a project filter and a spend column (sum of session cost) |
| W3 | "Recruits them automatically" | Recruitment follows the **user's approval** of the plan, roster and budget ([AGENT_LIFECYCLE.md](../AGENT_LIFECYCLE.md)) | Copy: "recruits them for each project once you approve the plan" |
| W4 | "Five core **agents**" | Only the Master Agent and the Feedback Agent use a model. The other three pillars are deterministic services ([CORE_PILLARS.md §1](../CORE_PILLARS.md#1-what-a-pillar-is)). | Copy: "five core pillars", so users do not expect five model sessions (cost, data sent) |
| W5 | DevOps Engineer with skills **Docker, Git** | Agent containers get **no Docker socket and no git**. The Repo Manager does all git work on the host. Mediated Docker operations are a "Later" item ([DEVELOPMENT_ROADMAP.md](../DEVELOPMENT_ROADMAP.md#later-unscheduled)). | Treat skills as knowledge (writing Dockerfiles, Compose and CI files), not tools. Show permissions separately. A DevOps role that *runs* containers needs an owner decision. |
| W6 | Built-in roles: Frontend, Backend, QA, DevOps, AI Engineer | **Decided by the owner (2026-12-14):** the five pillars first. Phase 2 ships only the reference Frontend Developer until M2.12, when the role set is chosen. | Build the screen for any number of roles |
