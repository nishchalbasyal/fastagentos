# AgentOS — Isolation Architecture

- **Status:** designed in Phase 1 (2026-12-14). **Not implemented.** The only things that exist are the platform probe `scripts/probe-isolation.sh` and its results (§13). Everything else here is the Phase 2 target.
- **Decision record:** [ADR 0015](decisions/0015-provider-neutral-gateway-and-runner-images.md), which supersedes [ADR 0010](decisions/0010-container-isolated-execution-plane.md): provider-tagged gateway routes and one runner image per Agent runtime; the boundary itself is unchanged.
- **Related:** [RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md) covers capacity, device permissions and admission. [SECURITY.md](SECURITY.md) covers the overall threat model.

## 1. Purpose and principles

Every agent operates inside a defined execution boundary. No agent automatically receives access to any of these:
- the host operating system;
- other agents' workspaces, processes or sessions;
- project files outside its authorization;
- API keys and credentials;
- the database.

Principles:
1. **Isolation is enforced by mechanism, not by instructions.** A prompt that says "do not touch X" is a courtesy. The boundary is container flags, mounts, networks and the gateway.
2. **Least privilege, per session.** Every permission an agent has comes from one `ExecutionGrant`, issued for one session and revoked when it ends (§6).
3. **Git worktrees are not a security boundary.** They isolate *changes* (branches, files on disk), not *access*. Security comes from the container. A worktree only decides which directory gets mounted.
4. **The control plane is trusted; the execution plane is not.** Anything an agent produces (files, tool output, requests) is treated as untrusted input by the control plane.
5. **Credentials stay outside the boundary.** Containers authenticate to the Agent Gateway with a short-lived session token. The gateway injects real credentials. This follows Anthropic's Agent SDK secure-deployment guidance: "The agent sends requests without credentials, the proxy adds them, and forwards the request to its destination."

## 2. Control plane and execution plane

```mermaid
flowchart LR
  subgraph HOST[macOS host: trusted]
    subgraph CP[Control plane: one Python process]
      MA[Master Agent] --- SM[Session Manager] --- FA[Feedback Agent]
      MAM[MultiAgent Manager] --- RM[Repo Manager]
      POL[Policy service] --- RDM[Resource & Device Mgr] --- ISO[Isolation Manager]
      GW[Agent Gateway<br/>127.0.0.1:58787]
    end
    KEY[(API key / provider creds<br/>in process memory)]
    WT[(Worktrees<br/>~/.agentos/workspaces)]
    GIT[(User repo .git)]
  end
  subgraph VM[Docker Desktop Linux VM]
    PG[(postgres<br/>default network)]
    RELAY[agentos-relay<br/>default + agentos-exec]
    subgraph EXEC[agentos-exec network: internal, no gateway route]
      W1[worker container<br/>session A]
      W2[worker container<br/>session B]
      FC[feedback check container]
    end
  end
  ISO -->|Docker Engine API| VM
  W1 & W2 & FC -->|HTTP + session token| RELAY -->|host.docker.internal| GW
  GW -->|HTTPS + real key| LLM[(Model provider)]
  GW -->|CONNECT, allowlisted domains only| NET[(Internet)]
  WT -. bind mount, scoped .-> W1
  RM --> GIT
  CP --> PG
```

| | Control plane | Execution plane |
|---|---|---|
| Members | 5 pillars; policy, experience and packages services; Isolation Manager; Resource & Device Manager; Agent Gateway; API | Ephemeral containers: specialist worker sessions, Feedback check runs, Feedback review sessions |
| Runs as | One host process (the user's account) | One container per session, non-root, from `agentos/agent-runner:<version>` |
| Trust | Trusted code (AgentOS itself) | Untrusted: model-driven, reads untrusted repository content |
| Can reach | PostgreSQL, Docker API, git, model provider, the internet (gateway) | **Only** `agentos-relay:8787`, which leads to the gateway |
| Holds secrets | Yes (in memory) | Never |

## 3. Control-plane components: isolation decisions

The requirement says to choose process-level or container-level isolation for each management component, based on its privileges and threat model.

| Component | Where it runs | Privileges | Main threat | Decision |
|---|---|---|---|---|
| Master Agent | host process | DB (own tables); starts work through other pillars | prompt injection through repository content steering planning | **Process-level.** Its model sessions have **no built-in tools** (`tools=[]`), only read-only in-process MCP tools, and their output is schema-validated. With no tools, injected text cannot act. It only produces a plan that code validates and the user approves. |
| Session Manager | host process | Isolation Manager API, stream reading | runaway or hostile sessions | **Process-level.** Never executes agent output; treats streams as data. |
| Feedback Agent | logic: host process; checks and reviews: **containers** | read-only workspace | running untrusted tests or builds; injection in the reviewed code | **Split.** Deterministic logic in-process. Anything that executes project code, or reads it with a model, runs in the execution plane, read-only. |
| MultiAgent Manager | host process | DB (own tables) | none beyond data integrity | **Process-level.** No model sessions in v1. |
| Repo Manager | host process | git on the user's repository | git hooks / fsmonitor executing repository-controlled code on the host | **Process-level, hardened.** Every git call runs with `-c core.hooksPath=/dev/null -c core.fsmonitor=false`. It never runs project code. Containers never see `.git`. |
| Isolation Manager | host process | Docker Engine API (root-equivalent) | it is the only holder of Docker access | **Process-level.** The only module with Docker access; it applies flags from a fixed template. The socket is **never** mounted into any container. |
| Agent Gateway | host process, separate listener | real credentials | token theft, budget bypass, open proxy | **Process-level.** Separate port, its own auth domain (session tokens only), strict routes (§5). |
| Resource & Device Manager | host process | read-only host and Docker metrics | none significant | **Process-level.** |

Why not containerize the control plane too: it needs the Docker API and git access to the user's repository. Putting it in a container would require mounting the Docker socket and the repository, which grants more than running it on the host does.

## 4. Execution environments

### 4.1 Kinds

| Kind | Purpose | Workspace mount | Tools | Egress |
|---|---|---|---|---|
| `worker` | a specialist doing a task | worktree read-only, `write_paths` read-write | from the grant (e.g. Read, Edit, Write, Glob, Grep, Bash) | model via gateway, plus grant `egress_domains` (default none) |
| `feedback_check` | run tests, lint, build | worktree read-only at `/src`; copied to a scratch volume `/work` | shell (the check commands only) | grant `egress_domains` (e.g. a package registry), default none |
| `feedback_review` | model review against acceptance criteria | worktree read-only | `Read`, `Grep`, `Glob` only | model via gateway only |

### 4.2 Container template

Applied by the Isolation Manager from the grant and the resource allocation. There are no other code paths that start containers.

| Setting | Value | Source |
|---|---|---|
| Image | `agentos/agent-runner:<agentos-version>` (pinned by digest). Python 3.13, `claude-agent-sdk`, common toolchains (Node.js, Python). **No git, no Docker CLI.** | built in Phase 2 |
| User | non-root, fixed uid (on Linux, matched to the host user for bind-mount ownership) | template |
| Root filesystem | `--read-only`, with `tmpfs` for `/tmp` and `$HOME` | template |
| Capabilities | `--cap-drop ALL`, `--security-opt no-new-privileges` | template |
| Resources | `--cpus`, `--memory` (and equal `--memory-swap`), `--pids-limit`, disk quota on the scratch volume | Resource & Device Manager allocation |
| Wall clock | enforced by the Session Manager (§9) | grant `timeout_s` |
| Network | `agentos-exec` only (`internal: true`) | template |
| Devices | none. No `--device`, no `--gpus`, no `--privileged` | template; device grants are platform-gated ([RESOURCE_AND_DEVICE_MANAGEMENT.md §2](RESOURCE_AND_DEVICE_MANAGEMENT.md#2-host-device-permission-model)) |
| Environment | `ANTHROPIC_BASE_URL=http://agentos-relay:8787/model`, `ANTHROPIC_AUTH_TOKEN=<session token>`, `HTTPS_PROXY=http://agentos-relay:8787` (only when `egress_domains` is non-empty), `CLAUDE_CONFIG_DIR=/agentos/claude`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` | template + grant |
| Never present | the Docker socket, the host home, `~/.ssh`, `~/.aws`, `~/.config`, `.git` metadata, other sessions' directories, real credentials | template, verified after start (§8, step 6) |

### 4.3 Mounts

| Container path | Host path | Mode |
|---|---|---|
| `/workspace` | `$AGENTOS_HOME/workspaces/<project>/<task>/` | **read-only** |
| `/workspace/<p>` for each `p` in `write_paths` | the same subdirectory | read-write (layered on top) |
| `/workspace/.git` | an empty read-only file | masks the worktree's link to the user's repository |
| `/agentos/claude` | `$AGENTOS_HOME/sessions/<session>/claude/` | read-write: this session's SDK transcripts only |
| `/agentos/session.json` | `$AGENTOS_HOME/sessions/<session>/session.json` | read-only: the `SessionSpec` minus secrets |
| `/work` (`feedback_check` only) | a per-run Docker volume, deleted after the run | read-write |

Directory-granular `write_paths` are enforced by the kernel: writes elsewhere fail with `EROFS`. Glob-style scopes are additionally verified by `RepoManager.verify_scope` before anything is integrated.

### 4.4 Network

- `agentos-exec` is a Docker network created with `internal: true`, which gives it no route out.
- The only other member is `agentos-relay` (`alpine/socat`), which is also on the default network. It forwards `:8787` to `host.docker.internal:$AGENTOS_GATEWAY_PORT`.
- The gateway listens on the host's `127.0.0.1`.
- PostgreSQL is not on `agentos-exec`, so containers cannot reach it.
- Containers on `agentos-exec` can reach each other at the network level. The plan is to start each container with no published ports and nothing listening. Per-session internal networks (one relay attachment each) are a hardening option if this becomes a concern (§12).

Verified on the development machine on 2026-12-14 by `scripts/probe-isolation.sh` (§13): internal network → internet **blocked**; → host directly **blocked**; → relay → host service on `127.0.0.1` **works**.

### 4.5 Runner protocol

The `agentos-runner` entrypoint in the image runs these steps:
1. Read `/agentos/session.json`.
2. Call the Agent SDK's `query()` with:
   - `cwd=/workspace`;
   - `setting_sources=[]` (no user, project or local settings files are loaded);
   - `tools` and `disallowed_tools` from the grant;
   - `max_turns` and `max_budget_usd` from the grant;
   - `output_format` if the spec has one;
   - `resume` when the session is recovering.
3. Write every SDK message as one JSON line on stdout. The Session Manager reads this stream through the Isolation Manager.
4. Register a `PreToolUse` hook that re-checks each tool call against the grant (defence in depth, §12), and a `PreCompact` hook that emits a checkpoint request line.
5. Expose in-process MCP tools that call the gateway's agent API:
   - `report_progress(steps_done, next_step, notes)`;
   - `request_approval(kind, details)`;
   - `query_memory(q)` (only if the grant allows it);
   - `fetch_artifact(ref)`.
6. Exit `0` with a final result line, or non-zero on error.

## 5. Agent Gateway

The only endpoint containers can reach. It is part of the control-plane process, but runs as a separate listener.

| Route | Purpose | Authorization |
|---|---|---|
| `POST /model/v1/messages` (+ `/v1/messages/count_tokens`) | Model calls | The session token must be valid, unexpired and unrevoked, and the session's spend must be under its grant budget. The real key or provider credentials are injected; the client's `Authorization` is stripped. Responses are **streamed without buffering** (Claude Code stalls on buffered streams). `anthropic-*` headers and the body are forwarded unchanged. |
| `/agent-api/v1/progress`, `/approvals`, `/memory/search`, `/artifacts/{ref}` | Backend-mediated access to AgentOS data | The token's grant must include the capability, and every object must belong to the token's project and task. Agents never get database credentials. |
| `CONNECT host:443` (HTTPS proxy) | Package registries etc. | `host` must be in the grant's `egress_domains`. Default deny. Every attempt is logged. |

**Session token lifecycle:**
1. The policy service generates 32 random bytes when it issues a grant.
2. Only the SHA-256 hash is stored (in `execution_grants`).
3. The plain token is handed to the Isolation Manager for the container environment.
4. The token is valid until the grant expires or is revoked.
5. Revocation takes effect on the next request.

**Budget enforcement:**
- The gateway meters the usage in each response (input, output and cache tokens), priced from a versioned price table, and adds it to the session's spend.
- When spend would exceed the grant's `budget_usd`, new requests get HTTP 402 with an explanatory body.
- This is a **hard** limit. The SDK's `max_budget_usd` stays as an inner soft limit, because Anthropic documents that its client-side estimate "can pass this value".

**Other providers:**
- For Bedrock, Vertex and Foundry, the gateway signs or authenticates upstream with the host-side cloud credentials.
- Containers always speak the Anthropic Messages format to the gateway.
- This is verified per provider in Phase 2. It is a known risk (§12).

## 6. Execution grants

An `ExecutionGrant` is the complete, explicit set of permissions for one session.

| Field | Meaning |
|---|---|
| `read_paths`, `write_paths` | Workspace-relative paths. Write implies read. |
| `tools_allowed`, `tools_denied` | SDK tool names and scoped rules (e.g. `Bash(git push*)` denied) |
| `egress_domains` | HTTPS CONNECT allowlist. Default `[]`. |
| `capabilities` | Agent-API capabilities: `progress`, `approvals`, `memory.read`, `artifacts.read` |
| `devices` | Default `[]` ([RESOURCE_AND_DEVICE_MANAGEMENT.md §2](RESOURCE_AND_DEVICE_MANAGEMENT.md#2-host-device-permission-model)) |
| `secrets` | Named secrets the gateway may inject for allowlisted domains. Default `[]`. Values never enter the container. |
| `cpu`, `memory_mb`, `pids`, `disk_mb`, `timeout_s` | From the resource allocation |
| `budget_usd`, `max_turns` | Session cost and turn limits |
| `approval_required` | Operation kinds that must pause for a human (e.g. `dependency.add`, `egress.new_domain`) |
| `token_sha256`, `issued_at`, `expires_at`, `status` | Lifecycle (`active`, `revoked`, `expired`) |

**How a specialist receives permissions:**

```text
effective grant = package permissions.yaml   (what the agent declares it may ever need)
                ∩ role policy                 (what this role may have on this machine)
                ∩ project policy              (what this project allows)
                ∩ task grant                  (what this task needs: write_paths from the plan, budget, resources)
```

1. When the plan is approved, the user approves each task's `write_paths`, budget and resources, along with any non-default permission. A non-default permission is anything beyond the role default, such as an egress domain or a device. Each one is listed separately in the approval.
2. At dispatch, the policy service computes the intersection and stores the grant. It writes `policy.permission.granted` to the audit log.
3. The Isolation Manager turns the grant into mounts, flags and environment. The gateway enforces its network, model, budget and agent-API parts.
4. A request for more during the session goes through the `request_approval` tool and creates an `approvals` row. If the user approves, the policy service issues a **new** grant and the session is restarted from a checkpoint; grants are never widened in place.

**How a specialist loses permissions** (all paths write to `access_audit_log`):

| Trigger | Effect |
|---|---|
| Session ends (completed, failed, timed out) | Grant `revoked`. Token rejected. Container stopped and removed. Mounts gone. Allocation released. |
| `expires_at` reached (default: session timeout + 10 min) | Grant `expired`. The sweeper interrupts the session if it is still running. |
| User revokes (Resources or Workforce screen) | Grant `revoked`. The Session Manager interrupts the session immediately (after a checkpoint where possible). |
| Policy changed to something stricter | Active grants that now exceed the policy are revoked. Their sessions checkpoint and stop. |
| Repeated denied actions | Interrupt and escalate (see the [CORE_PILLARS.md Session Manager failures table](CORE_PILLARS.md#6-session-manager)). |

```mermaid
stateDiagram-v2
  [*] --> active: issue_grant (dispatch)
  active --> revoked: session ended / user revoked / policy tightened
  active --> expired: expires_at passed
  revoked --> [*]
  expired --> [*]
```

## 7. Repository and workspace isolation

The required workflow, mapped to the mechanism that enforces each step:

| # | Step | Mechanism |
|---|---|---|
| 1 | Repo Manager provisions a dedicated worktree and branch | `git worktree add` under `$AGENTOS_HOME`, on branch `agentos/<slug>/task-<id>` from the integration HEAD |
| 2 | An authorized agent receives access to that workspace | The grant mounts **only** this worktree, read-only, with `write_paths` read-write and `.git` masked |
| 3 | The agent completes its task | It runs inside its container; it cannot see other worktrees or the user's checkout |
| 4 | Changes are recorded as commits or reviewable diffs | The Session Manager triggers `RepoManager.snapshot()` at checkpoints and on completion. Commits are made **on the host**, with hooks disabled. |
| 5 | The Feedback Agent evaluates | Read-only check and review containers. Scope verification through the Repo Manager. |
| 6 | Repo Manager integrates and handles conflicts | `--no-ff` merge into the integration branch. A conflict aborts the merge and blocks the task with the file list. |
| 7 | Human approval for high-risk operations | Delivery into the user's branch, branch deletion, push, and dependency additions are approval-gated by policy |

**Preventing simultaneous uncontrolled modification of the same files:**
1. **Write scopes are declared up front.** Every task in an approved plan has `write_paths`.
2. **Overlap serialisation.** The Master Agent never runs two tasks at once whose `write_paths` overlap (`RepoManager.overlapping_changes`).
3. **Kernel enforcement.** Each container can write only its own `write_paths` in its own worktree.
4. **Post-hoc verification.** `verify_scope` rejects changes outside the scope before integration.
5. **Conflicts surface at integration**, never as silent overwrites, because every task has its own branch.

Agents have no git inside containers (no `.git`, and no git binary in the image). History, branches and merges are Repo Manager operations on the host.

## 8. Execution lifecycle

```mermaid
sequenceDiagram
  autonumber
  participant MAM as MultiAgent Mgr
  participant RDM as Resource & Device Mgr
  participant POL as Policy
  participant SM as Session Manager
  participant ISO as Isolation Manager
  participant D as Docker
  participant GW as Gateway
  MAM->>RDM: request_admission(ResourceRequest)
  RDM-->>MAM: launch + allocation (or queue / reduce / reject)
  Note over POL: Master Agent asks Repo Manager for the workspace, then Policy for the grant
  POL-->>SM: grant (token issued, hash stored)
  SM->>ISO: provision(EnvironmentSpec = grant + allocation + workspace)
  ISO->>D: create container (template §4.2), attach agentos-exec only
  ISO->>D: inspect: verify mounts, user, caps, network, no socket
  ISO-->>SM: environment ready (or provision failure)
  SM->>D: start, attach to stdout stream
  D->>GW: model / agent-API / CONNECT requests (token)
  SM->>SM: checkpoints (hooks, progress, interval)
  D-->>SM: exit (code, OOMKilled)
  SM->>POL: revoke grant
  SM->>ISO: remove container + scratch volume
  SM->>RDM: release allocation
```

| Stage | What happens | What is kept |
|---|---|---|
| Admission | capacity check ([RESOURCE_AND_DEVICE_MANAGEMENT.md §5](RESOURCE_AND_DEVICE_MANAGEMENT.md#5-admission-scheduling)) | the allocation row |
| Provision | container created from the template, then verified by `docker inspect` against the grant. **Any mismatch → destroy, fail closed.** | the `execution_environments` row |
| Run | stream → events. Gateway enforcement. | events, gateway usage |
| Checkpoint | snapshot commit + progress + SDK session position | `checkpoints` rows, commits |
| Exit | the exit code and OOM flag classify the outcome | the outcome on the session |
| Cleanup | grant revoked, container and scratch volume removed, allocation released | worktree (until integration), transcripts, artifacts, commits |

Containers are **ephemeral and per session**: none run permanently for an agent. Recovery creates a new container on the same worktree and session directory.

## 9. Failure handling

| Failure | Detection | Response | Without repeating completed work because… |
|---|---|---|---|
| Container crash | Docker `die` event, non-zero exit, no result line | Session `interrupted(crashed)` → retry from the checkpoint (max 2, backoff) | the resume prompt lists the completed steps and the snapshot commit; the files are still in the worktree |
| Agent timeout | Session Manager wall clock | checkpoint → SIGTERM → 20 s → SIGKILL → `timed_out` → the Master Agent decides (retry with more time needs approval) | the checkpoint was taken before the stop |
| Resource exhaustion (OOM, pids) | `OOMKilled`, pids limit errors | `interrupted(resource_exhausted)` → the Resource & Device Manager may grant a larger tier on retry, within policy | same as a crash |
| Disk exhaustion | resource sampler | new provisioning blocked. At the critical level, running sessions are checkpointed and suspended. | checkpoints precede suspension |
| Interrupted session (backend restart) | startup recovery | containers survive a backend restart, so the stream is **reattached**; if gone, recover from the checkpoint | the stream is reattached from the last persisted event |
| Unauthorized access attempt | kernel `EROFS`, gateway 403s, `PreToolUse` denials | `policy.permission.denied` is logged with details. Repeated attempts → interrupt + approval. The grant is never widened automatically. | — |
| Network failure (provider) | gateway upstream errors | the SDK retries → the gateway returns 503 → backoff → after repeated failure the project pauses | the session resumes from its checkpoint |
| Network failure (gateway/relay down) | relay container not running; connection refused | the Isolation Manager restarts the relay. Sessions retry. | — |
| Partial task completion | the session ends without a final result, or evaluation `needs_changes` | the snapshot captures the partial work; the next attempt continues on the same branch | the work is committed on the task branch |
| Provisioning verification mismatch | post-create `docker inspect` | destroy the container, fail the session, raise an alert. **Fail closed.** | — |

## 10. Resource efficiency

- **No permanent containers.** A container exists only while a session runs.
- **One shared base image** (`agentos/agent-runner`), pulled once and pinned by digest. Project-specific images are a later option, built `FROM` it.
- **Per-project dependency caches.** Named volumes for npm/pip caches, mounted read-write at cache paths only. They speed up installs without widening workspace access.
- **Cleanup:**
  - containers and scratch volumes are removed at session end;
  - worktrees are removed after integration;
  - orphaned containers (labelled `agentos.session_id`) and worktrees are reaped on startup.
- **Preserved:** commits on task branches, transcripts, evaluation reports and logs, until the project is deleted or the user prunes them.
- Limits are configurable globally, per project and per role ([RESOURCE_AND_DEVICE_MANAGEMENT.md](RESOURCE_AND_DEVICE_MANAGEMENT.md)).

## 11. Threat assumptions

| Assumption | Consequence |
|---|---|
| The user, their macOS account and the AgentOS code are trusted. | The control plane runs with the user's privileges. |
| Model output is **untrusted**. It can be steered by prompt injection from repository files, web content, dependencies or issue text. | Everything an agent does is confined by mechanism, and its output is validated as data. |
| Community packages are **untrusted** until reviewed. Their instructions are prompts, not code. | Their declared permissions are shown at install and capped by policy. |
| The repository's own content (scripts, hooks, build files) is **untrusted**. | It is only ever executed inside containers. git runs with hooks disabled on the host. |
| Docker Desktop's VM and runtime are trusted to enforce namespaces, cgroups and networks. | A container escape is outside what AgentOS alone can prevent (§12). |
| The model provider receives the prompts and context that agents send. | Documented to users. Nothing else leaves the machine without explicit user action. |

## 12. Security limitations

These are stated plainly, so nobody mistakes the design for more than it is:
1. **Container ≠ VM.** Agent containers share the Docker Desktop VM's Linux kernel with each other and with PostgreSQL. A kernel or runtime escape would cross agent boundaries, but would still be inside the VM, not on macOS. Stronger runtimes (gVisor `runsc`, microVMs) are documented upgrade paths, not v1 features.
2. **The egress allowlist bounds where data can go, not what is sent.** Within an allowed domain, an agent can send any data it can read. Anthropic's guidance makes the same point: "Within your proxy's allowlist, the agent can send data to any allowed domain." Keep `egress_domains` empty unless needed.
3. **Within its write scope, a compromised agent can damage files.** This is bounded by branch isolation, Feedback Agent review and approval before delivery, but not prevented.
4. **The session token is visible inside the container.** A hostile agent can use it, but only within its grant and only until the session ends.
5. **The `PreToolUse` hook is defence in depth, not the boundary.** The boundary is the container plus the gateway.
6. **Agent containers can reach each other at the network level** on the shared `agentos-exec` network. Nothing listens by design. Per-session networks are the hardening step if needed.
7. **Linux differs.** On Linux, `host.docker.internal` resolves to the bridge gateway, and a service bound to `127.0.0.1` is not reachable there. The gateway must bind to the Docker bridge address, or the relay must use another path. This is designed for, not yet tested.
8. **The gateway's non-Anthropic provider paths** (Bedrock, Vertex, Foundry) are unverified until Phase 2.
9. **Bind-mount ownership and permissions** behave differently on macOS (virtiofs) and on Linux (uid mapping). This needs per-platform tests.
10. **Docker Desktop resource limits** are bounded by the VM's allocation, not by the host ([RESOURCE_AND_DEVICE_MANAGEMENT.md §9](RESOURCE_AND_DEVICE_MANAGEMENT.md#9-platform-limitations)).

## 13. Verification evidence

`scripts/probe-isolation.sh` tests the platform assumptions this design depends on. Result on the development machine, 2026-12-14 (Docker 29.9.3, Darwin arm64):

```text
PASS no_internet          container on an internal network cannot reach https://example.com
PASS no_direct_host       ...cannot reach a host service directly via host.docker.internal
PASS relay_reaches_host   ...can reach a 127.0.0.1 host service through a relay container on both networks
PASS readonly_rootfs      --read-only root filesystem rejects writes
PASS non_root             --user 65534:65534 is honoured
PASS no_docker_socket     no Docker socket inside the container
ALL ISOLATION PROBES PASSED (Docker 29.9.3 on Darwin arm64)
```

Control: the same internet check on Docker's default bridge network returned `REACHABLE`, confirming the probe can tell the difference.

Not yet verified (Phase 2):
- the Agent SDK's bundled binary running in a linux/arm64 container through the gateway;
- streaming through the relay;
- `write_paths` layered mounts on virtiofs;
- the provider paths for Bedrock, Vertex and Foundry.

## 14. Implementation status

| Item | Status |
|---|---|
| Platform probe script | **Implemented and run** (§13) |
| Isolation Manager, Agent Gateway, runner image, relay service, grants | Planned: Phase 2 milestone M2.7, after the five pillars ([DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md)) |
