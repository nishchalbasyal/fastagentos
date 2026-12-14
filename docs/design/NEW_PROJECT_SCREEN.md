# Design reference: New project (intake) screen, dark mode

- **Source:** the owner's design idea, received 2026-12-14. It is the dark theme of the shell shared by all screens.
- **Image:** not saved in the repository; it was shared without a file on disk. Save it as `docs/design/new-project-dark-concept.png`.
- **Status:** design direction for M2.6 (intake) and M2.9 (UI). Nothing is built, and every value is sample data.

## 1. What the screen shows

This screen opens from **New chat**.

**Main area:**
- a "Master Agent" chip and the breadcrumb "01 / Project intake";
- the title "What are we building?" and the line "Describe your project in your own words. I'll draft a plan and assemble the right specialists for it.";
- a text box ("Describe an outcome, a repository, or a task…") with **+**, a "Local workspace" chip and a send button;
- three examples to try: "Build an analytics dashboard", "Add tests to an existing repo", "Review a pull request";
- **Recent projects (on this device):**

  | Project | Description · repository | Status |
  |---|---|---|
  | Atlas Dashboard | Internal analytics · `atlas/dashboard` | Plan ready |
  | API Reliability | Service checks · `platform/api` | Complete |
  | Design Tokens | Package maintenance · `design/tokens` | Draft |

- a note: "You describe the work. Conduit organizes it. No agents to create or connections to draw. Review the proposed plan before any specialist runs."

**Right column:**
- **Workforce preview:** the Master Agent "Waiting for your brief", and "No specialists recruited";
- a card titled "Your workspace stays local".

## 2. Where each element's data comes from

| Element | Source |
|---|---|
| Send | `MasterAgent.start_project(ProjectRequest)`. The text becomes the goal description. Discovery questions follow. |
| Recent projects | `projects` (name, description, repository, status): Plan ready = `awaiting_plan_approval`, Complete = `completed`, Draft = `draft` |
| Workforce preview | `MultiAgentManager.propose_roster` once a plan draft exists |
| "Review the proposed plan before any specialist runs" | the plan + roster + budget approval gate ([AGENT_LIFECYCLE.md](../AGENT_LIFECYCLE.md)) |

The intake is free text, but it maps onto the existing `start_project` call. It does **not** need the general project chat (D1 in [PROJECT_WORKSPACE_SCREEN.md](PROJECT_WORKSPACE_SCREEN.md#3-differences-from-the-current-documents-to-resolve-before-m29)).

## 3. Differences from the current documents

| # | Mockup | Documents today | Proposed handling |
|---|---|---|---|
| N1 | **"Your workspace stays local"** | Model inference sends prompts and the code context agents need to the model provider (Anthropic). The brief requires saying so clearly ([SECURITY.md §2](../SECURITY.md#2-what-leaves-the-machine)). | **Required copy fix.** Add: "Prompts and the code your agents work on are sent to your model provider (Anthropic) for inference. Nothing else leaves this device." |
| N2 | No repository picker visible (only **+**) | FR-PROJ-1/2 require one local git repository, refused if it is not a git repo or is dirty | Use **+** to choose a repository. The backend lists folders, because a browser cannot pass a path. Show the git check result before sending. |
| N3 | "Build an analytics dashboard" (no repository yet) | Every project needs an existing repository | Offer "New repository": the Repo Manager runs `git init` in a chosen empty folder and makes an initial commit. Owner decision. |
| N4 | Example "Review a pull request" | No remote or hosting-service access in v1. Agents have no network beyond the model gateway. | Use v1-capable examples, for example "Review a local branch". |
| N5 | Dark theme | Theme is not specified | Light and dark themes from shared tokens; the choice is stored in `user_settings`. Check that body text meets WCAG AA contrast (4.5:1) in both themes; some secondary labels look faint in this mockup. |
