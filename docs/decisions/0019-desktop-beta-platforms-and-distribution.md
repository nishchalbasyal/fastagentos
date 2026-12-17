# 0019. Desktop Beta platforms and distribution

- Status: Accepted
- Date: 2026-12-17
- Supersedes in part:
  - [PRODUCT_REQUIREMENTS.md](../PRODUCT_REQUIREMENTS.md): NFR-8 and §10 item 1;
  - [SYSTEM_ARCHITECTURE.md](../SYSTEM_ARCHITECTURE.md) §13: the Windows row;
  - [ADR 0011](0011-resource-and-device-manager.md): its macOS-only platform scope;
  - [RESOURCE_AND_DEVICE_MANAGEMENT.md](../RESOURCE_AND_DEVICE_MANAGEMENT.md) §9: the Windows row;
  - [SECURITY.md](../SECURITY.md): "OS keychain after Phase 2";
  - [DEVELOPMENT_ROADMAP.md](../DEVELOPMENT_ROADMAP.md): the M2.8 and M2.9b rows, and two "Later" items.

  The old text stays in each document, marked as superseded.
- Related: [ADR 0018](README.md) (reserved: the desktop shell, decided after the M2.9b spike)

## Context

AgentOS is a public, open-source, local-first product. Today it runs only from a clone of this repository, with uv and Python tooling. It has been tested only on macOS (Apple silicon, Docker Desktop).

The owner wants a downloadable Desktop Beta that users install without a development setup. The Beta is an early real-world testing release: about one month of use, then fixes, a regression run and a stable release.

Earlier documents said "Windows is not a v1 target" and "Python is not bundled". The owner now requires macOS **and** Windows for the Beta. Cross-platform compatibility is a core product requirement.

On Windows the current code doesn't import:
- the package installer and validator use `os.O_NOFOLLOW` and `os.O_DIRECTORY`, which Windows lacks;
- `os.chmod(..., follow_symlinks=False)` raises there.

## Decision

1. **Platforms.**

   | Platform | Status | Reference setup |
   |---|---|---|
   | macOS 14+, Apple silicon | **Beta**; primary development machine | Docker Desktop; Xcode Command Line Tools (for Git) |
   | Windows 11, x64 | **Beta** | Docker Desktop with the WSL2 backend in Linux-containers mode; Git for Windows 2.45+ |
   | Linux x64 | **Next** | Ubuntu 24.04, Docker Engine (rootful) |
   | Intel Macs, Windows on ARM, Windows 10, other Linux distros | Not in the Beta | — |

   An OS is supported only after its own acceptance run, with a written report. The Beta is declared only when both macOS and Windows pass.

   Docker Desktop is the supported container engine on macOS and Windows. Other engines are detected and reported as unsupported.

   Linux is accepted when:
   - the GNU `stat` check failure is fixed;
   - the gateway binds to the Docker bridge address, never a wider one;
   - the container uid matches the host user;
   - the isolation probes pass on Ubuntu 24.04;
   - a Linux package ships.

2. **Distribution.**
   - Installers for macOS and Windows are published on GitHub Releases.
   - Users need Docker Desktop and Git, and nothing else. Git is detected, not bundled; when it's missing, the app shows how to install it.
   - Updates are verified with an update signature, a free key pair that is separate from OS code signing.
   - Paid code signing (Apple Developer ID with notarisation; Windows Authenticode) is an optional release stage and is off for the Beta. The release notes give the steps for opening an unsigned build.

3. **Managed backend runtime.**
   - The installer ships a pinned `uv` binary.
   - On first launch it creates a private Python 3.13 environment under `~/.agentos` from the repository's lockfile.
   - It installs the Claude Agent SDK from the package index there, rather than redistributing it.
   - The backend is not frozen into a single executable.

4. **Data folder.** `~/.agentos`, with the `AGENTOS_HOME` override, stays the default on every OS.

5. **OS-specific code stays narrow.** There is no general platform layer. The existing POSIX code is kept as it is. OS-specific code is added only where a second implementation is needed:
   - a **secret store** (macOS Keychain, Windows Credential Manager, and a fake for tests);
   - **Docker endpoint discovery** from the active Docker context;
   - **file security** for package installation and runtime directories (owner-only, read-only, link and reparse-point checks);
   - **Git differences**, only if Windows tests prove them.

   Pillars never import OS-specific modules.

6. **Credentials.**
   - Onboarding stores the model-provider key in the OS secret store, in an item AgentOS creates and owns.
   - AgentOS never reads another program's credentials (the red lines in [ADR 0014](0014-model-providers-and-agent-runtimes.md) apply).
   - The environment and `.env` stay as the developer path.
   - The gateway still holds keys only in memory, and containers never receive them.

7. **Isolation is the same on every platform.**
   - Each OS proves each control with probes and records the results in a per-OS capability matrix.
   - If a control fails, the feature that depends on it is blocked with a reason.
   - Agent work never runs on the host.
   - The runner image is built for `linux/arm64` and `linux/amd64`.

8. **Recovery in the Beta.** The roadmap order is unchanged.
   - Quitting or a crash drains Sessions to `interrupted`, removes their containers and revokes gateway tokens.
   - An interrupted Task can be restarted from its beginning or discarded.
   - Completed Tasks and integration commits are never repeated.
   - Mid-Task resume and reattach (M2.10) must be complete before the **stable** release, not the Beta.

9. **Continuous integration.** GitHub Actions:
   - Tier 1 (unit and contract) on Ubuntu, macOS and Windows runners, on every pull request.
   - Tier 2 (real Docker and PostgreSQL) on Ubuntu runners.
     - Hosted macOS and Windows runners can't run Linux containers.
     - Tier 2 on those OSes runs on the owner's machines at milestone boundaries and before each release.

10. **The desktop shell is not decided here.** ADR 0018 records the framework after a spike at the start of M2.9b. The shell must:
    - support macOS and Windows from one codebase;
    - hold no business logic;
    - talk to the backend only through its local API.

## Consequences

- The Windows track (issues #47–#55) is Beta work. Each milestone from M2.7 on includes its Windows part.
- New code is needed for:
  - the secret store;
  - Docker endpoint discovery;
  - a Windows branch for file security;
  - a Windows inventory adapter in the Resource & Device Manager;
  - a lifecycle API (drain, status, reconcile) in M2.9b;
  - installer builds for two OSes.
- The PRD's Phase 2 success criterion 2 (resume from checkpoint) is met by M2.10, which now gates the stable release.
- Windows Tier 2 and the Windows acceptance run need the owner's Windows laptop.
- Without paid signing, first-time users see Gatekeeper and SmartScreen warnings. The release notes must explain them.

## Alternatives considered

- **macOS only for the Beta, Windows later.** Rejected: the owner requires both platforms for the Beta.
- **A general platform interface with POSIX and Windows adapters for every OS-dependent call.** Rejected: it abstracts code that already works on macOS and Linux. Only the proven differences get OS-specific code.
- **Freezing the backend (PyInstaller, Nuitka).** Rejected: it is fragile with native wheels, Windows antivirus often flags it, and it would mean a second build system.
- **Requiring users to install uv and Python.** Rejected: users would need a development setup.
- **Moving the data folder to each OS's application-data directory.** Rejected for now: `~/.agentos` works everywhere and needs no migration.
- **Pulling M2.10 recovery into the Beta.** Rejected by the owner. The Beta restarts interrupted Tasks instead.
