# 0011. Resource & Device Manager as shared infrastructure with admission control

- Status: Accepted; platform scope superseded in part by [0019](0019-desktop-beta-platforms-and-distribution.md) (Windows host + WSL2 VM added as capacity domains; Linux is next)
- Date: 2026-12-14

## Context

The owner requires AgentOS to manage the physical device as well as isolation:
- device permissions (filesystem, shell, network, camera, microphone, USB, Docker, host commands, credentials), denied by default and technically enforced;
- hardware discovery and capacity monitoring;
- admission scheduling (launch, queue, reduce, reject);
- adaptive management (pressure, throttling, timeouts, graceful suspension);
- a dashboard.

The Resource & Device Manager must be a shared infrastructure service, not a sixth pillar.

Measured on the development machine (2026-12-14):

| | Host | Docker Desktop VM |
|---|---|---|
| CPU | Apple M5, 10 cores | 10 CPUs |
| Memory | 24 GiB | 7.7 GiB |
| GPU | Apple GPU, not available to containers | — |

## Decision

- `agentos.infrastructure.resources.ResourceDeviceManager` owns inventory, capacity snapshots, admission and resource policies ([RESOURCE_AND_DEVICE_MANAGEMENT.md](../RESOURCE_AND_DEVICE_MANAGEMENT.md)).
- The MultiAgent Manager calls `request_admission` before every launch. The decision is a pure function over measured capacity, configured reserves, active allocations and pressure.
- **Permissions:**
  - the **policy service decides** (rules, grants, approvals, audit);
  - the **Resource & Device Manager checks feasibility** per platform;
  - the **Isolation Manager and the gateway enforce**.
- **Two capacity domains** (host, container runtime) are tracked separately. On macOS the Docker VM bounds containers.
- **Pressure** lowers concurrency (AIMD). At critical levels, sessions are suspended only **after** a checkpoint attempt.
- **Devices** that the platform cannot pass to containers (all of them on macOS Docker Desktop) are rejected with a reason. They never fall back to broader access. A GPU is never assumed.

## Consequences

- The host stays protected from resource exhaustion by construction.
- Users can see why work is queued (with real numbers), and can change Docker Desktop's VM size to get more capacity.
- New tables: `device_inventory`, `resource_snapshots`, `resource_allocations`, `resource_policies`, plus `access_audit_log` (policy service).
- Platform adapters are needed per OS. Linux is designed for but untested.

## Alternatives considered

- **A fixed worker-pool size.** Rejected: it ignores the actual hardware and the Docker VM limit.
- **A sixth pillar.** Rejected per the owner's instruction. It makes no project decisions.
- **Admission by instantaneous usage only.** Rejected: bursty agents would overcommit memory and get OOM kills. Admission sums allocated limits instead, and uses measured usage for pressure.
