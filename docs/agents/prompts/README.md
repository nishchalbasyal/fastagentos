# Worker prompts

How to send one: open the file, copy all of it, and paste it into the worker named by its folder. When the worker replies, paste the reply into a Claude session so Claude can review it.

Claude (as controller) writes every new prompt here, in `codex/` or `copilot/` (or at this level when either worker may take it), and updates this table.

## Current

| Prompt | Worker / where it works | Issues | State |
|---|---|---|---|
| `copilot/copilot-60-fix-round-1.md` | Copilot, same chat, `agentos-m251-04` | #60 | **Ready to send.** Fixes the over-broad `sk-` pattern (redacted branch names like `task-…`). |
| `copilot/copilot-59-resume.md` | Copilot, same chat, `agentos-m251-03` | #59 | **Ready to send.** `.venv` built by the controller; uv cache workaround. Blocks #63 and #67. |
| `copilot/copilot-60-openai-key-redaction.md` | Copilot, `agentos-m251-04` | #60 | Sent; first round uncommitted, see fix round 1. |
| `copilot/copilot-59-package-format-v1alpha2.md` | Copilot, `agentos-m251-03` | #59 | Sent; blocked by sandbox, see resume prompt. |
| `codex/codex-61-docker-endpoint-discovery.md` | Codex, `agentos-cpp-05` (controller created it and its `.venv`) | #61 | **Ready to send / resend.** Blocks #68, #74, #87. Windows hand check is owner-run. |

Sandboxed workers cannot reach the local test database or write `~/.cache/uv`: they verify with `bash scripts/check.sh tests/unit` and `UV_CACHE_DIR=<worktree>/.venv/uv-cache`; the controller runs the full suite before accepting.
| `m2.5-feedback-agent-implement.md` | Codex or Copilot (owner chooses), `agentos-m2.5` | #33–#42 | **Ready to send.** Plan approved and committed (41a3e82). |
| `codex/codex-6-fix-round-2.md` | Codex, `agentos-m2.2-lifecycle` | #6 | Done in 2eca27f; accepted. |
| `codex/codex-5-6-fix-round-1.md` | Codex, `agentos-m2.2-lifecycle` | #5, #6 | Done in d8d5794; accepted. #5 and #6 closed. |
| `copilot/copilot-4-8-fix-round-1.md` | Copilot, `agentos-m2.2-adapter` | #4, #8 | Done in 514df6f, 5eaf5f1; accepted. Real call and probe passed; #4, #8 closed. |
| `copilot/copilot-21-fix-commit-m2.4-plan.md` | Copilot, new chat; commits in `agentos-m2.4` | #21 | Done in 9fd127d; accepted. #21 closed. |
| `codex/codex-9-fix-commit-m2.3-plan.md` | Codex, new chat; commits in `agentos-m2.3` | #9 | Done in 5b18648; accepted. #9 closed. |
| `codex/codex-9-revise-m2.3-plan.md` | Codex, in `AI System` | #9 | Done on 2026-12-16 (fixes 1–20 applied to the draft); reviewed, corrections in the prompt above. |

## Later

Send only after Claude confirms the milestone's plan is committed on its branch:

| Prompt | Worker / where it works | Issues |
|---|---|---|
| `codex/codex-m2.3-implement.LATER.md` | Codex, `agentos-m2.3` | #10–#20 (**ready now**: the M2.3 plan is committed, 5b18648) |
| `copilot/copilot-m2.4-implement.LATER.md` | Copilot, `agentos-m2.4` | #22–#29 (**ready now**: the M2.4 plan is committed, 9fd127d) |

## Old prompts

Prompts already sent, superseded or duplicated were moved on 2026-12-16 to `AI System/.superpowers/archive/2026-12-16/` (local, git-ignored), together with a list of where each came from. Some prompts above still read inputs from `.superpowers/` (plan drafts, fix lists, report folders); those paths are unchanged and still valid.
