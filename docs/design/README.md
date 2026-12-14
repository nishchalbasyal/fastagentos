# UI design direction

The owner's screen designs, received 2026-12-14. Each screen has a note that maps every element to the table and pillar that feed it, and lists where the design and the architecture documents differ. These are inputs for milestone **M2.9** ([DEVELOPMENT_ROADMAP.md](../DEVELOPMENT_ROADMAP.md)). **No UI is built.**

| Screen | Note | Image |
|---|---|---|
| Project workspace (agent network, agent inspector, project chat) | [PROJECT_WORKSPACE_SCREEN.md](PROJECT_WORKSPACE_SCREEN.md) | [project-workspace-concept.png](project-workspace-concept.png) |
| Workforce | [WORKFORCE_SCREEN.md](WORKFORCE_SCREEN.md) | not saved yet: `workforce-concept.png` |
| Agent library, with the Import local package dialog | [AGENT_LIBRARY_SCREEN.md](AGENT_LIBRARY_SCREEN.md) | screen not saved yet: `agent-library-concept.png`; dialog: [import-package-dialog-concept.png](import-package-dialog-concept.png) |
| Run activity panel | [RUN_ACTIVITY_PANEL.md](RUN_ACTIVITY_PANEL.md) | [run-activity-concept.png](run-activity-concept.png) |
| Resources & devices, with the default limits dialog | [RESOURCES_SCREEN.md](RESOURCES_SCREEN.md) | not saved yet: `resources-concept.png`, `default-limits-dialog-concept.png` |
| New project intake (dark mode) | [NEW_PROJECT_SCREEN.md](NEW_PROJECT_SCREEN.md) | not saved yet: `new-project-dark-concept.png` |
| Agent details (one specialist in one project: assignment, logs, grant, allocation) | [AGENT_DETAILS_SCREEN.md](AGENT_DETAILS_SCREEN.md) | not saved yet: `agent-details-concept.png` |

## Shared shell (all screens)

- **Brand:** "Conduit" (see the name decision in [IMPLEMENTATION_STATUS.md §7](../IMPLEMENTATION_STATUS.md#7-open-decisions-owner)).
- **Navigation:** Local workspace, New chat, Projects, Workforce, Agent library, Activity, System resources, Settings. The breadcrumbs number the sections ("05 Workforce", "06 Local packages", "07 Local system").
- **Status:**
  - "Local backend" in the top bar;
  - "Local device connected" and "Backend online" at the bottom of the sidebar. These come from `GET /api/health` and Docker availability.
- **Other:** a light/dark toggle (the dark theme is shown in [NEW_PROJECT_SCREEN.md](NEW_PROJECT_SCREEN.md)), and a local profile with no sign-in.
- **Style:** light, calm, monospace labels, one violet accent. This matches the PRD's "clarity over decoration".

## Decisions these designs raise

These are the ones that change what gets built. Details are in each note.

1. **Free-text project chat** with the Master Agent ([D1](PROJECT_WORKSPACE_SCREEN.md#3-differences-from-the-current-documents-to-resolve-before-m29)).
2. **Runs** within a project, each on its own branch (D2).
3. **Navigation:** the designs have no Dashboard and no Agent Experience section, and add New chat (D3).
4. **Product name:** "Conduit". If it is adopted, the package format keys (`agentos/package/v1alpha1`, `compatibility.agentos`) and the code namespace should change **before** Phase 2 code (D7, [L4](AGENT_LIBRARY_SCREEN.md#3-differences-from-the-current-documents)).
5. **The DevOps role and Docker/git:** v1 agent containers have no Docker socket and no git ([W5](WORKFORCE_SCREEN.md#3-differences-from-the-current-documents)).
6. ~~The built-in role set~~ **Decided (2026-12-14):** the five pillars are built first; more roles come in M2.12 (W6).
7. **Reviewer packages** (such as Database Reviewer): workers, or Feedback Agent profiles (L5).
8. **A local package inbox** that is indexed and searchable (L1), and manifest `category`/`summary` fields (L2).
9. **Package archive name and format:** `.conduitzip` in the design vs `.agentpkg.tar.gz` in the spec. This follows the name decision ([I1](AGENT_LIBRARY_SCREEN.md#4-import-local-package-dialog)).
10. **Letting a container reach a port on your Mac** (the design's QA request for `127.0.0.1:4173`). The architecture forbids this today. Recommendation: run the app under test inside the same container instead ([R3](RESOURCES_SCREEN.md#3-differences-from-the-current-documents)).

11. **Greenfield projects:** starting a project with no repository, where AgentOS creates one ([N3](NEW_PROJECT_SCREEN.md#3-differences-from-the-current-documents)).
12. **Agent details:** one execution log plus a separate events list, or one merged list ([G7](AGENT_DETAILS_SCREEN.md#3-differences-from-the-current-documents)); and whether "Manage resource limits" may restart a running agent with new limits (G10).

Corrections the designs need (no decision required):
- **Say that prompts and code context go to the model provider.** "Your workspace stays local" alone is misleading (N1). Required by the brief.
- **Show the Docker VM as its own capacity domain.** On macOS it, not the Mac's RAM, limits how many agents run (R1).
- **Mark the GPU "host only, not available to agents"** (R2).
- **Treat default limits as ceilings, and show how many agents fit** (S1, S2).
- **The browser uploads packages** to the local backend; it cannot pass a file path (I2).
- **One workspace per task, not per role** (A4, R8, G4).
- **Show what an agent can actually touch:** the workspace is read-only except the granted `write_paths`, and agents have no git ([G1, G3](AGENT_DETAILS_SCREEN.md#3-differences-from-the-current-documents)).

Copy fixes that need no decision:
- "model gateway only" instead of "no network" (D5, L3, S3);
- "expire when the task's session ends" instead of "with the run" (R4);
- "five core pillars" instead of "five core agents" (W4);
- recruitment "once you approve the plan" (W3).
