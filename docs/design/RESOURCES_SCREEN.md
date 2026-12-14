# Design reference: Resources & devices screen and default limits dialog

- **Source:** the owner's design ideas, received 2026-12-14.
- **Images:** not saved in the repository. Both were shared without a file on disk. Save them as `docs/design/resources-concept.png` and `docs/design/default-limits-dialog-concept.png`.
- **Status:** design direction for M2.8 (Resource & Device Manager) and M2.9 (UI). Nothing is built, and every value is sample data.

## 1. What the screen shows

**Header:**
- breadcrumb "07 / Local system" and the title "Resources & devices";
- the line "Monitor this host, inspect isolated environments, and control agent allocation and permissions.";
- an **Edit default limits** button.

**Four hardware cards (sample machine: an AMD/NVIDIA desktop):**

| Card | Hardware | Usage | Note |
|---|---|---|---|
| CPU | AMD Ryzen 9 7900 | 4 / 24 threads | 20 available |
| RAM | DDR5 | 7.8 / 32 GB | 12 GB reserved for run #014 |
| GPU / VRAM | NVIDIA RTX 4070 | 0.8 / 12 GB | 11.2 GB available |
| Storage | Local NVMe workspace | 198 / 512 GB | 3 GB reserved for run #014 |

**Other parts:**
- **Storage advisory** (amber): "workspace cache is growing · The local package cache is using 18 GB. Review it before starting storage-heavy runs."
- **Isolated environments (4 workspaces):**

  | Agent | Worktree | CPU | Memory | Status |
  |---|---|---|---|---|
  | Frontend Developer | `atlas/frontend` | 0.7 cores | 1.2 GB | Running |
  | Backend Developer | `atlas/backend` | 0.9 cores | 1.6 GB | Running |
  | QA Engineer | `atlas/qa` | 0 cores | 0.2 GB | Queued |
  | DevOps Engineer | `atlas/devops` | 0 cores | 0 GB | Complete |

- **Permission requests (1 pending):** "Outbound access request: QA Engineer requests one local test endpoint for AT-07. No external destinations are included. `127.0.0.1:4173` / this run only." There is a **Review permission request** button.
- **Default isolation policy:** "Workspace-only filesystem access. Network denied by default. Limits apply per isolated agent environment, and exceptions expire with the run."

**Default limits dialog** (from **Edit default limits**):
- "Limits apply to newly started isolated environments. Running environments keep their current allocation."
- CPU ceiling 2 cores · Memory 4 GB · Disk 1 GB · Network denied by default.
- Buttons: **Cancel** and **Save limits**.

The design follows [RESOURCE_AND_DEVICE_MANAGEMENT.md](../RESOURCE_AND_DEVICE_MANAGEMENT.md) in the essentials:
- a per-environment table with live use;
- pending permission requests with a review step;
- grants that expire;
- limits that apply only to new environments, which matches "limits are set when a container is created and never changed in place".

## 2. Where each element's data comes from

| Element | Source |
|---|---|
| Hardware cards | `device_inventory` + the latest `resource_snapshots` ([RESOURCE_AND_DEVICE_MANAGEMENT.md §3](../RESOURCE_AND_DEVICE_MANAGEMENT.md#3-device-discovery-and-inventory)) |
| "Reserved for run" | the sum of the project's `resource_allocations` in `reserved` or `active` |
| Storage advisory | `resources.capacity.low` / `resources.pressure.changed` (domain `disk`) |
| Isolated environments | active `resource_allocations` + the live container stats; worktree from `workspaces` |
| Permission requests | pending `approvals` of kind permission, and the requested grant (`policy.approval.requested`) |
| Default isolation policy, limits dialog | `resource_policies` (global) and the grant defaults of the policy service |

## 3. Differences from the current documents

| # | Mockup | Documents today | Proposed handling |
|---|---|---|---|
| R1 | One set of host numbers (CPU, RAM, GPU, disk) | **Two capacity domains.** On macOS, agents are limited by the Docker Desktop VM (here 7.7 GiB), not by host RAM (24 GiB) ([§4](../RESOURCE_AND_DEVICE_MANAGEMENT.md#4-capacity-model)) | Add a "Containers" row or card: Docker VM CPU and memory, allocated / allocatable. Without it the screen shows plenty of free RAM while agents queue. |
| R2 | GPU card with "11.2 GB available" | Agents get **no GPU in v1**. On macOS, containers cannot use the GPU at all. | Label the card "host only, not available to agents" (the wireframe in [§8](../RESOURCE_AND_DEVICE_MANAGEMENT.md#8-resources-dashboard) already does). The sample machine is a Linux desktop. macOS is the v1 platform. |
| R3 | **Outbound access to `127.0.0.1:4173`** | Containers **cannot reach the host** (probe-verified), and the egress allowlist covers internet hosts through the gateway. Inside a container, `127.0.0.1` is the container itself. | If the server under test runs **in the same container**, no permission is needed. Run the app and its tests together in the Feedback Agent's check container. Letting a container reach a port on your Mac would be a new, approval-gated grant kind through the gateway. **Recommendation: not in v1.** Owner decision. |
| R4 | "Exceptions expire with the run" | Grants expire with the **session** (narrower) or at their expiry time | Keep the session scope. Copy: "expire when the task's session ends". |
| R5 | QA Engineer "Queued" using 0.2 GB; DevOps "Complete" listed | A queued allocation has no container yet. Completed containers are removed. | Queued rows show the **requested** size and the reason for waiting. Completed environments move to history. The count shows running + queued. |
| R6 | "Package cache 18 GB", under the title "workspace cache" | Disk is watched with free-space thresholds. There is no per-category usage. | Add a usage breakdown (workspaces, packages, transcripts, backups under `$AGENTOS_HOME`; Docker images and volumes from `docker system df`), and name the real consumer, with a cleanup action. |
| R7 | No concurrency control or pressure level | The wireframe has "2 running / limit 3", −/+, Pause all, and pressure per domain | Keep these. They are how the user steers admission. |
| R8 | Worktrees per role (`atlas/qa`) | Per task | As [RUN_ACTIVITY_PANEL.md](RUN_ACTIVITY_PANEL.md#3-differences-from-the-current-documents) A4 |
| S1 | One default for every environment: 2 cores / 4 GB / 1 GB disk | Per-role requests come from packages (developer worker 1 CPU / 2 GB / 5 GB; Feedback check 2 CPU / 3 GB / 5 GB), **capped by policy** | Treat the dialog's values as **ceilings**, as its "CPU ceiling" label says. Reject a ceiling below a role's minimum, or say which roles it would block (here: a 1 GB disk is below every role's 5 GB). |
| S2 | No consequence shown | Capacity is known | Show the effect: "with these limits, 1 agent fits at once in the 5.9 GiB available to agents". On this machine a 4 GB memory ceiling allows one agent at a time. |
| S3 | Network "Denied by default" | Model gateway only; other destinations need a per-task grant | Same copy fix as [PROJECT_WORKSPACE_SCREEN.md](PROJECT_WORKSPACE_SCREEN.md#3-differences-from-the-current-documents-to-resolve-before-m29) D5 |
| S4 | Limits only | Settings also covers reserves, timeouts, `max_concurrency` and disk thresholds ([§4](../RESOURCE_AND_DEVICE_MANAGEMENT.md#4-capacity-model)) | Keep those in Settings, under an "Advanced" section |
