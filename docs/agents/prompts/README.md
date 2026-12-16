# Worker prompts

How to send one: open the file, copy all of it, and paste it into the worker named by its folder. When the worker replies, paste the reply into a Claude session so Claude can review it.

Claude (as controller) writes every new prompt here, in `codex/` or `copilot/`, and updates this table.

## Current

| Prompt | Worker / where it works | Issues | State |
|---|---|---|---|
| `codex/codex-6-fix-round-2.md` | Codex, `agentos-m2.2-lifecycle` | #6 | **Ready to send.** One item: recovery must skip Sessions this manager is still running. |
| `codex/codex-5-6-fix-round-1.md` | Codex, `agentos-m2.2-lifecycle` | #5, #6 | Sent; done in d8d5794. #5 accepted. |
| `copilot/copilot-4-8-fix-round-1.md` | Copilot, `agentos-m2.2-adapter` | #4, #8 | Sent; reply pending. A1 and P1 required; A3, A4, P2 small. |
| `copilot/copilot-21-fix-commit-m2.4-plan.md` | Copilot, new chat; commits in `agentos-m2.4` | #21 | **Ready to send.** Apply corrections A–I and commit the M2.4 plan. |
| `codex/codex-9-revise-m2.3-plan.md` | Codex, in `AI System` | #9 | Sent twice on 2026-12-16; both runs were interrupted. Resend, or tell Claude the plan is done. |

## Later

Send only after Claude confirms the milestone's plan is committed on its branch:

| Prompt | Worker / where it works | Issues |
|---|---|---|
| `codex/codex-m2.3-implement.LATER.md` | Codex, `agentos-m2.3` | #10–#20 |
| `copilot/copilot-m2.4-implement.LATER.md` | Copilot, `agentos-m2.4` | #22–#29 |

## Old prompts

Prompts already sent, superseded or duplicated were moved on 2026-12-16 to `AI System/.superpowers/archive/2026-12-16/` (local, git-ignored), together with a list of where each came from. Some prompts above still read inputs from `.superpowers/` (plan drafts, fix lists, report folders); those paths are unchanged and still valid.
