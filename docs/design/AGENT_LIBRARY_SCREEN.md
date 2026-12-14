# Design reference: Agent library screen

- **Source:** the owner's design idea, received 2026-12-14 as a screenshot in the conversation.
- **Image:** not saved in the repository yet. It was shared without a file on disk. Save it as `docs/design/agent-library-concept.png`.
- **Status:** design direction for M2.9 (local packages) and Phase 4 (Hub). Nothing is built, and every value in the image is sample data.

## 1. What the screen shows

- **Header:**
  - breadcrumb "06 / Local packages";
  - the line "Inspect, import, and update agent packages without connecting to an online registry.";
  - an **Import local package** button.
- **Banner:** "Local library · 5 packages indexed. Search your on-device package directory. A community registry is not required."
- **Category filters:** All packages, Engineering, Quality, Infrastructure, AI. There is also a search box.
- **One card per package:**
  - name, discipline and version;
  - a one-line description;
  - "Skills & tools";
  - a permission summary ("workspace only · no network");
  - a compatibility line ("CONDUIT ≥ 0.9 / LOCAL");
  - actions: **Installed**, **Update locally** or **Import package**, and **Inspect**.

  Sample cards:

  | Package | Version | Skills & tools | Action |
  |---|---|---|---|
  | Frontend Developer | 1.8.2 | React, TypeScript | Installed |
  | Backend Developer | 2.1.0 | Node.js, PostgreSQL | Installed |
  | QA Engineer | 1.4.0 | Playwright, Vitest | Installed |
  | DevOps Engineer | 1.6.1 | Docker, Git | Installed |
  | AI Engineer | 1.3.0 | Python, evaluation | Update locally |
  | Database Reviewer | 1.0.0 | SQL, schema review | Import package |

- **Footer:** "Packages can be imported from disk and verified before permissions are granted."

This matches the package design: local first, no registry required, verification before any permission is granted ([AGENT_PACKAGE_SPEC.md §15](../AGENT_PACKAGE_SPEC.md#15-installation-validation)), and updates that never delete earlier versions ([§16](../AGENT_PACKAGE_SPEC.md#16-rollback)).

## 2. Where each element's data comes from

| Element | Source |
|---|---|
| Name, version, description | `manifest.yaml` (`name`, `version`, `description`) |
| Skills & tools | `contents.skills` + `agent.yaml` tool requests |
| Permission summary | `permissions.yaml` |
| Compatibility line | `compatibility.agentos` + the installation source (`LOCAL`; `HUB` in Phase 4) |
| Installed | a `package_installations` row for this id and version |
| Update locally | a newer version of an installed id was found. Installing it shows the **permission diff** first (§15 step 8). |
| Import package | a valid package that is not installed |
| Inspect | the manifest, permissions, `CHECKSUMS` digest, changelog and benchmarks, **before** anything is installed |

## 3. Differences from the current documents

| # | Mockup | Documents today | Proposed handling |
|---|---|---|---|
| L1 | An **indexed on-device package directory** ("5 packages indexed"; search finds packages that are not installed yet) | Packages are installed from a path the user picks. There is no scanned directory. | Add an import folder, `$AGENTOS_HOME/packages/inbox/`, scanned on demand. Each package found is validated (§15 steps 1–7) and listed as *installed*, *update available*, *not installed* or *invalid (reason)*. Installing still needs the permission review. |
| L2 | Category filters (Engineering, Quality, Infrastructure, AI) and a short discipline line | The manifest has `keywords`, but no category or summary | Add optional `category` (fixed set) and `summary` (≤ 120 characters) fields to `v1alpha1`. Without them, derive the values from `keywords`. |
| L3 | "Permissions: workspace only · **no network**" | Every container can reach the model gateway; other egress is allowlisted | Copy: "workspace only · model gateway only" |
| L4 | **"CONDUIT ≥ 0.9"** | The key is `compatibility.agentos`, and `apiVersion` is `agentos/package/v1alpha1` | If the product is renamed, rename these **before** Phase 2 code is written. Renaming later means a package format migration. |
| L5 | **Database Reviewer**, a reviewing specialist | Judging deliverables is the Feedback Agent's job. Specialists are workers. | Decide whether reviewer packages are workers that get review tasks from the Master Agent, or review profiles the Feedback Agent loads. Recommendation: profiles, so judging stays in one pillar. |
| L6 | DevOps Engineer: "Bootstraps containers", with **Docker, Git** | No Docker socket and no git inside agent containers | Same as [WORKFORCE_SCREEN.md](WORKFORCE_SCREEN.md) W5 |
| L7 | "5 packages indexed", but 6 cards | n/a | Define the counts: installed (5) vs found on disk (6) |

## 4. Import local package dialog

![Import local package dialog](import-package-dialog-concept.png)

Opened by **Import local package**. It shows:
- the label "Local device", the title "Import local package" and the text "Choose a package from this device. Conduit will check the manifest and show its permissions before installing.";
- a summary: "Supported: .conduitzip or a package folder · Source: local filesystem · Package selected: none";
- the buttons **Cancel** and **Choose package…**.

It matches the spec's rule that nothing is installed before validation and a permission review ([AGENT_PACKAGE_SPEC.md §15](../AGENT_PACKAGE_SPEC.md#15-installation-validation)). The installation is recorded with source `file`.

| # | Mockup | Documents today | Proposed handling |
|---|---|---|---|
| I1 | **`.conduitzip`** archive | `<name>-<version>.agentpkg.tar.gz` ([AGENT_PACKAGE_SPEC.md §2](../AGENT_PACKAGE_SPEC.md#2-layout)) | The extension follows the name decision. Keep tar.gz inside: it is already specified, and both formats need the same path and symlink checks. For example: `<name>-<version>.conduitpkg`. Owner decision, together with the name. |
| I2 | "Choose package…" from the device | The UI is a web page served by the local backend. **A browser cannot give the backend a file path.** | Upload the archive (or a folder, through a directory upload) to the local API, which writes it to a fresh temporary directory and runs §15. The size limits of §15 step 1 apply to the upload. The package inbox folder (L1) covers packages that are already on disk. |
| I3 | Only the selection step is designed | §15 also has validation results and the permission review (a diff for updates) | Design two more states: the validation result (each failed check with its reason), and the permission review with **Install** and **Cancel** |
| I4 | "check the manifest" | Validation also checks integrity (`CHECKSUMS`), path safety and forbidden content | Copy: "check its integrity and contents, and show its permissions" |
