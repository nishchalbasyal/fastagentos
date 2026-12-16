# AgentOS — Resource and Device Management

- **Status:** designed in Phase 1 (2026-12-14). **Not implemented.** The hardware figures in §4 were measured on the development machine. Everything else is the Phase 2 target.
- **Decision record:** [ADR 0011](decisions/0011-resource-and-device-manager.md).

## 1. Role and position

The **Resource & Device Manager** (`agentos.infrastructure.resources.ResourceDeviceManager`) is a **shared infrastructure service, not a sixth pillar**. It owns no project decisions. It answers three questions for everyone else:
1. What hardware is there, and how much of it is free? (discovery and monitoring)
2. May this work start now, and with what limits? (admission scheduling)
3. Is this device or resource permission satisfiable and safe on this machine? (device permission enforcement, together with the policy service and the Isolation Manager)

```mermaid
flowchart LR
  MA[Master Agent] -- pressure / admission events --> RDM
  MAM[MultiAgent Manager] -- request_admission --> RDM[Resource & Device Manager]
  SM[Session Manager] -- suspend on critical pressure --> RDM
  FA[Feedback Agent] -- check-run requests via MAM path --> RDM
  RM[Repo Manager] -- disk guard before new worktrees --> RDM
  POL[Policy service] -- device and permission rules --> RDM
  RDM -- allocation limits --> ISO[Isolation Manager]
  RDM -- reads --> HOST[(Host metrics)]
  RDM -- reads --> DOCK[(Docker Engine API:<br/>info, stats, events)]
```

**Division of labour for permissions**, so that each permission has exactly one decider and one enforcer:

| Component | Role |
|---|---|
| Policy service | **Decides.** Stores the rules, composes grants, runs approvals, writes the audit log. |
| Resource & Device Manager | **Checks feasibility and capacity.** Does the device exist? Can containers on this platform use it? Do the limits fit? It also turns allocations into concrete numbers. |
| Isolation Manager | **Applies.** Turns grant + allocation into container flags, mounts and devices, then verifies the running container matches. |
| Agent Gateway | **Applies at runtime** to network egress, secrets and backend access. |

## 2. Host device permission model

Rules:
1. Everything is **denied by default**.
2. An agent gets only what its assigned task needs.
3. Permissions are **separated by agent, project and task**. Each rule has a scope (`global | project | agent | role | task`), and the effective grant is the intersection across levels. A deny at any level wins.
4. Sensitive kinds need **explicit human approval** at grant time.
5. Every rule and grant can **expire** (`expires_at`) and be **revoked**. Revocation re-evaluates active grants immediately ([ISOLATION_ARCHITECTURE.md §6](ISOLATION_ARCHITECTURE.md#6-execution-grants)).
6. Every decision is written to the append-only **`access_audit_log`**: granted, denied, approval requested or decided, revoked, expired.
7. **No agent container ever receives unrestricted host access.** There is never `--privileged`, never the Docker socket, never a host root or home mount.

Device access is **technically enforced**: by not providing the access, by kernel mounts, by the network, or by the gateway. It is never enforced only by instructions.

| Permission kind | Default | Approval | Enforcement mechanism | macOS + Docker Desktop (v1) | Linux (future) |
|---|---|---|---|---|---|
| `fs.read` (path-scoped) | task workspace only | no (within workspace) | bind mounts: only granted paths exist in the container | yes | yes |
| `fs.write` (path-scoped) | the task's `write_paths` | at plan approval | read-only workspace mount with read-write sub-mounts for `write_paths`; the kernel returns `EROFS` elsewhere | yes | yes |
| `fs.execute` | allowed only via `shell.exec` | with `shell.exec` | without a shell tool nothing executes. Docker bind mounts cannot be made `noexec` per path, so execution is not separately enforceable inside writable paths. | partial (see limitation) | partial |
| `fs.delete` | within `write_paths` | at plan approval | the kernel cannot separate delete from write on a mount. Enforced by scoped tool rules (e.g. `Bash(rm *)` denied when not granted) **and** post-hoc `verify_scope`, which rejects deletions outside `fs.delete` scope before integration. | yes (post-hoc) | yes (post-hoc) |
| `shell.exec` | role-dependent (developer roles yes; review no) | no for role defaults | SDK `tools` / `disallowed_tools` (`"Bash"` removed from context) | yes | yes |
| `network.egress` (domain-scoped) | none (model via gateway only) | **yes**, per new domain | internal Docker network + gateway CONNECT allowlist | yes (probe-verified) | yes |
| `device.camera`, `device.microphone` | denied | **yes** | not passed into containers | **impossible**: Docker Desktop on macOS cannot pass them to Linux containers. Requests are rejected with that reason. | `--device` only with grant + approval |
| `device.usb` | denied | **yes** | not passed | **impossible** on Docker Desktop for macOS in v1. Rejected. | `--device /dev/bus/usb/...` with grant + approval |
| `device.gpu` | denied (never assumed) | **yes** | not passed | **impossible**: Apple GPUs (Metal) are not available to Linux containers. Rejected. | `--gpus` with the NVIDIA Container Toolkit, if `docker info` shows the runtime |
| `docker.ops` | denied | **yes** | the Docker socket is never mounted. **v1: no mechanism, always rejected.** Future: a gateway route through which the Isolation Manager runs sibling containers under the same template. | rejected | rejected (future: mediated) |
| `host.command` | denied | **yes** | agents have no path to the host. **v1: no mechanism, always rejected.** Future, if ever: a fixed catalogue of commands executed by the control plane after approval. | rejected | rejected |
| `secret.use` (named) | none | **yes** | values never enter containers. The gateway injects the model credential. Other named secrets need a per-service proxy route (HTTPS cannot be modified without TLS interception). **v1: model credential only.** | model only | model only |
| Environment variables | template only | — | containers get the fixed template environment plus grant-derived variables. No host environment passthrough. | yes | yes |

## 3. Device discovery and inventory

Discovery runs at startup, on demand ("Refresh" in the Resources screen) and every 24 hours. The result is stored in `device_inventory`. Nothing is hard-coded: every limit derives from what is detected, plus the user's policy.

| Item | macOS source (v1) | Linux source (future) |
|---|---|---|
| CPU model, cores (performance/efficiency) | `sysctl machdep.cpu.brand_string hw.ncpu hw.perflevel0.physicalcpu hw.perflevel1.physicalcpu` | `/proc/cpuinfo`, `os.cpu_count()` |
| CPU utilisation, load | host metrics library (candidate: `psutil`) | same |
| RAM total and available | `sysctl hw.memsize`, `psutil.virtual_memory()` | same |
| Memory pressure | `sysctl kern.memorystatus_vm_pressure_level` (1 normal, 2 warn, 4 critical) | PSI `/proc/pressure/memory` |
| GPU type, VRAM | `system_profiler SPDisplaysDataType` (**host only**; recorded as "not available to containers") | `nvidia-smi --query-gpu=name,memory.total`; container GPU = the NVIDIA runtime present in `docker info` |
| Disk capacity and free (host) | `statvfs` on `$AGENTOS_HOME` | same |
| Disk free (Docker VM) | Docker Desktop's VM disk is not exposed by the Engine API. A tiny probe container runs `df -P /` every 5 minutes. | same filesystem as the Docker root: `statvfs` |
| Network availability | the gateway's reachability check to the provider endpoint, plus upstream error rates | same |
| Network bandwidth | **not measured in v1.** It cannot be measured reliably without generating traffic. Gateway throughput is shown as observed, not as capacity. | same |
| Container runtime capacity | `docker info`: `NCPU`, `MemTotal`, runtimes | same |
| Running containers and their usage | Docker Engine API: containers labelled `agentos.*`, `stats` stream (CPU %, memory, pids, block I/O) | same |
| Active and queued agents | DB: active sessions; `resource_allocations` with status `queued` | same |

## 4. Capacity model

There are **two capacity domains**. Admission must satisfy both.

| Domain | What runs there | Capacity on the development machine (measured 2026-12-14) |
|---|---|---|
| **Host** | control plane, host-side model sessions (Master Agent planning), the browser, the user's own apps | Apple M5, 10 cores (4 performance + 6 efficiency), **24 GiB** RAM, **308 GiB free** on the home volume. GPU: Apple M5 (Metal 4), **not usable by containers**. |
| **Container runtime** | PostgreSQL, the relay, every agent container | Docker Desktop Linux VM: **10 CPUs, 7.7 GiB** RAM (8,319,438,848 bytes) |

On macOS, **containers are bounded by the Docker Desktop VM, not by the host**. With 7.7 GiB in the VM, a 1.5 GiB reserve and about 0.3 GiB of baseline (PostgreSQL + relay), roughly 5.9 GiB is allocatable: three default 2 GiB workers do not fit, but two do. The Resources screen shows this explicitly. It also tells the user that raising Docker Desktop's memory setting is how to run more agents at once.

**Default resource policy** (all configurable globally and per project; per-role defaults come from agent packages and are capped by policy):

| Setting | Default | Why |
|---|---|---|
| `reserve_runtime_cpu` | 1.0 CPU | keeps PostgreSQL and the relay responsive |
| `reserve_runtime_memory_mb` | 1536 | PostgreSQL + relay + headroom inside the VM |
| `reserve_host_memory_percent` | 20 | protects the user's own applications |
| `cpu_overcommit` | 1.5 | CPU is throttled, not killed, so a modest overcommit is safe |
| `memory_overcommit` | 1.0 (none) | memory overcommit leads to OOM kills |
| `min_free_disk_gb_host` (warn / critical) | 10 / 5 | worktrees, transcripts, artifacts |
| `min_free_disk_gb_runtime` (warn / critical) | 5 / 2 | scratch volumes, image layers |
| `max_concurrency` | 3 | the upper bound for the dynamic limit |
| Worker request (developer roles) | 1 CPU, 2048 MB, 5 GB disk, 30 min, `gpu: none` | close to Anthropic's suggested starting point of "1 GiB RAM, 5 GiB disk, and 1 CPU per agent", with headroom for builds |
| Feedback check request | 2 CPU, 3072 MB, 5 GB, 20 min | test suites and builds |
| Feedback review request | 0.5 CPU, 1024 MB, 1 GB, 15 min | read-only model review |
| Host session (Master Agent planning) | 0 runtime; counts ~400 MB against host memory | the Claude Code process runs on the host |

## 5. Admission scheduling

Before any agent environment starts, the MultiAgent Manager asks for admission. Feedback check and review runs go through the same path.

```python
class ResourceRequest(BaseModel):     # contract, not existing code
    kind: Literal["worker", "feedback_check", "feedback_review", "host_session"]
    cpu: float                     # cores
    memory_mb: int
    disk_mb: int
    gpu: Literal["none", "optional", "required"] = "none"   # never assumed
    timeout_s: int
    priority: int = 50             # 0..100, from the plan; user-adjustable
    project_id: UUID
    task_id: UUID | None

class AdmissionDecision(BaseModel):
    decision: Literal["launch", "queue", "reduce", "reject"]
    reason: str                    # human-readable, with numbers
    allocation_id: UUID | None     # set for launch (status reserved) and queue (status queued)
```

**Decision procedure** (pure function over the request, the latest `CapacitySnapshot`, the active allocations and the policy):

```text
1. Feasibility: can this request EVER fit?
   - gpu == required and no container GPU on this platform           → REJECT ("no GPU available to containers on macOS/Docker Desktop")
   - cpu    > runtime.cpus − reserve_cpu                              → REJECT
   - memory > runtime.memory − reserve_memory − baseline_memory       → REJECT
   - disk   > free_disk − min_free_disk(critical)                     → REJECT
2. Pressure: is the machine already stressed?
   - any domain at CRITICAL                                           → REDUCE (queued; dynamic limit lowered)
   - any domain at WARN                                               → REDUCE (queued; no new launches)
3. Concurrency:
   - active_agents ≥ dynamic_limit (or project limit)                 → QUEUE
4. Headroom: sums of active allocations' limits, not instantaneous usage (conservative):
   - Σcpu + cpu       > (runtime.cpus − reserve_cpu) × cpu_overcommit → QUEUE
   - Σmemory + memory > runtime.memory − reserve_memory − baseline    → QUEUE
   - host available memory after the request < reserve_host_memory   → QUEUE
   - free_disk − disk < min_free_disk(warn)                           → QUEUE
5. Otherwise                                                          → LAUNCH: reserve the allocation and return the limits
```

- **`reduce`** means "not now, and the system is lowering its concurrency because of pressure". The request is queued like `queue`, and the Master Agent stops dispatching for that tick.
- **Queue order:** first-fit in priority order. The effective priority is `priority + minutes_waiting / 10` (aging). A starvation guard applies: once the head of the queue has waited 30 minutes, smaller requests may no longer jump ahead of it.
- **Re-evaluation** happens when an allocation is released, the pressure level drops, or the policy changes. Newly admitted requests produce `resources.admission.decided` (`launch`), which the Master Agent acts on.
- **Limits are applied** by the Isolation Manager: `--cpus`, `--memory` (with `--memory-swap` equal, so there is no swap), `--pids-limit`, and a size limit on the scratch volume. The Session Manager enforces the wall-clock timeout.
- **A GPU is never assumed.** `gpu: optional` launches without a GPU on platforms that have none, and records that.

## 6. Adaptive resource management

**Pressure levels** are evaluated every 5 seconds from the latest samples:

| Domain | WARN | CRITICAL |
|---|---|---|
| Host memory | macOS pressure level 2, or available < `reserve_host_memory_percent` | macOS pressure level 4, or available < half the reserve |
| Runtime memory | Σ container usage > 85% of the VM, or any OOM kill in the last 10 min | > 95% of the VM |
| Host CPU | 1-minute load / cores > 1.5 for 2 minutes | > 3.0 for 2 minutes |
| Disk (host or runtime) | free < `min_free_disk(warn)` | free < `min_free_disk(critical)` |

**Responses:**
- **Dynamic concurrency (AIMD):**
  - starts at `max_concurrency`;
  - WARN → `limit = max(1, limit − 1)`;
  - CRITICAL → `limit = max(1, ⌊limit / 2⌋)`;
  - after 10 minutes at NORMAL → `limit + 1`, up to `max_concurrency`.
- **CPU throttling.** Per-container `--cpus` caps are the throttle. CPU pressure only lowers concurrency; it never kills sessions.
- **Disk protection:**
  - WARN: block new workspaces and new sessions (the Repo Manager checks before `create_workspace`).
  - CRITICAL: also suspend running sessions, as below.
- **Graceful suspension.** At CRITICAL memory or disk, the manager picks sessions to suspend: lowest priority first, then most recently started. It picks the fewest that would restore the domain to WARN, and publishes them in `resources.pressure.changed`. For each one, the Session Manager:
  1. checkpoints it (snapshot commit plus progress);
  2. stops it (SIGTERM, 20 s grace, then SIGKILL);
  3. marks the task `blocked(resource)` and re-queues it automatically.

  **No agent is terminated without a checkpoint attempt.** If the checkpoint does not finish within 30 s, host safety wins: the session is stopped anyway and the incident is recorded.
- **Execution timeouts.** Per-request `timeout_s` is enforced by the Session Manager (see [CORE_PILLARS.md §6](CORE_PILLARS.md#6-session-manager)).
- **Cleanup.** On release:
  - the allocation becomes `released`;
  - the container and its scratch volume are removed;
  - a reconciliation pass reaps containers and volumes labelled `agentos.*` with no live session.

## 7. Failure handling

| Failure | Response |
|---|---|
| Docker not running or unreachable | Admission returns `reject("container runtime unavailable")`. The Master Agent pauses dispatch, the Resources screen shows the state, and work resumes when Docker returns. |
| Metrics source fails (e.g. `system_profiler` slow, probe container fails) | Use the last good value, marked stale. After 3 stale cycles, treat the domain as WARN (fail safe: no new launches). |
| Inventory changes (the user resized Docker Desktop's VM, unplugged a disk) | Detected on the next sample. Capacity and the queue are recomputed. Allocations that no longer fit are not killed; new admissions use the new numbers. |
| OOM kill despite limits | Recorded against the request profile. That role's retries use the next memory tier, if the policy allows. |
| A device-permission request for an unsupported device | Rejected with a platform-specific reason. It never falls back to broader access. |
| Allocation leak (a session ended without release) | The reconciliation sweep (every minute) releases allocations whose session is terminal. |

## 8. Resources dashboard

The "Resources" navigation section ([PRODUCT_REQUIREMENTS.md §9](PRODUCT_REQUIREMENTS.md#9-user-interface)). Only real, measured data; any unavailable metric is shown as "not available on this platform", never as a fake value.

```text
┌ Resources ─────────────────────────────────────────────────────────────────────┐
│ Hardware            Host: Apple M5 · 10 cores · 24 GiB · 308 GiB free           │
│                     Containers: Docker Desktop VM · 10 CPU · 7.7 GiB            │
│                     GPU: Apple M5 (host only, not available to agents)          │
│ Capacity            Runtime memory allocated [████████░░] 5.0 / 5.9 GiB          │
│                     (in use 3.5 · reserve 1.5)  CPU alloc 3.0 / 13.5   Disk ok   │
│ Pressure            Host: normal · Runtime: normal · Disk: normal                │
│ Concurrency         2 running / limit 3 (max 3)   [ − ] [ + ]   [Pause all]      │
├────────────────────────────────────────────────────────────────────────────────┤
│ Running agents      Frontend Dev · task T-12 · 0.8 CPU · 1.3/2.0 GiB · 11m [⏸][✕] │
│                     QA Engineer  · task T-14 · 1.6 CPU · 2.2/3.0 GiB ·  4m [⏸][✕] │
│ Queued              Backend Dev · T-15 · needs 2 GiB · waiting for memory (6m)   │
├────────────────────────────────────────────────────────────────────────────────┤
│ Permissions         Active grants (3)  ·  Pending requests (1) → [Review]        │
│                     T-14 QA: egress registry.npmjs.org (expires 18:40) [Revoke]  │
│ Warnings            17:52 OOM kill: Backend Dev T-09 (retry with 3 GiB queued)   │
└────────────────────────────────────────────────────────────────────────────────┘
```

**User controls:**
- set reserves, per-role limits and `max_concurrency`;
- pause or resume all agents, or one session;
- revoke any grant;
- approve or deny pending permission requests;
- change task priority;
- refresh the inventory.

Every control maps to a command on the owning component and produces an audit event.

## 9. Platform limitations

| Topic | macOS + Docker Desktop (v1 target) | Linux + Docker Engine (future) |
|---|---|---|
| Container capacity | Bounded by the Docker Desktop VM (here 10 CPU, 7.7 GiB), not by host RAM. The VM size is changed in Docker Desktop settings, not by AgentOS. | Containers share host capacity directly. Reserves protect the host. |
| GPU | **Not available to containers.** Apple Metal is not exposed to Linux VMs. | NVIDIA via `--gpus` when the NVIDIA Container Toolkit is installed. AMD/Intel are not planned. |
| Camera / microphone / USB | **Not available to containers.** | `--device` passthrough is possible. Approval-gated. |
| Memory pressure signal | `kern.memorystatus_vm_pressure_level` (host). The VM's pressure is inferred from container stats. | PSI (`/proc/pressure/*`) for host and containers |
| VM disk free | Needs a probe container (`df` in the VM) | Direct `statvfs` |
| Gateway reachability | `host.docker.internal` reaches host `127.0.0.1` through the relay (probe-verified) | Needs a bridge-address binding (see [ISOLATION_ARCHITECTURE.md §12](ISOLATION_ARCHITECTURE.md#12-security-limitations)) |
| `noexec` on bind mounts | not available per path | not available per path (possible with extra mount tooling; not planned) |
| Network bandwidth | not measured | not measured |
| Windows | Desktop Beta platform since [ADR 0019](decisions/0019-desktop-beta-platforms-and-distribution.md): capacity domains are the Windows host and the WSL2 VM (its limits from `.wslconfig`); adapters arrive in M2.8. Superseded text: "not a v1 target" | — |

## 10. Interface and data

```python
class ResourceDeviceManager(Protocol):     # contract, not existing code
    async def inventory(self, refresh: bool = False) -> DeviceInventory: ...
    async def snapshot(self) -> CapacitySnapshot: ...
    async def request_admission(self, req: ResourceRequest) -> AdmissionDecision: ...
    async def activate(self, allocation_id: UUID, environment_id: UUID) -> None: ...
    async def release(self, allocation_id: UUID) -> None: ...
    async def check_devices(self, devices: list[DeviceRequest]) -> DeviceCheck: ...   # feasibility per platform
    async def set_policy(self, policy: ResourcePolicy) -> None: ...
    async def resources_view(self) -> ResourcesView: ...                               # for the dashboard
```

- **Events:** `resources.admission.decided`, `resources.pressure.changed`, `resources.capacity.low`, `resources.inventory.changed`.
- **Tables:** `device_inventory`, `resource_snapshots` (7-day retention, downsampled to 1-minute points after 1 hour), `resource_allocations`, `resource_policies`. See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).

**Testing alone:**
- the admission procedure and pressure evaluation are pure functions, tested with table-driven cases over synthetic snapshots (including "one huge request never fits", "GPU required on macOS", "aging prevents starvation");
- the metric collectors have per-platform adapters, tested against recorded command outputs;
- one integration test runs real containers with tight limits and asserts that an OOM is detected.

## 11. Implementation status

| Item | Status |
|---|---|
| Hardware measurements in §4 | **Measured** on the development machine, 2026-12-14 |
| Everything else in this document | Planned: Phase 2 milestone M2.8. From M2.3 until then, a fixed-concurrency policy implements the same `admit()` interface ([DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md)) |
