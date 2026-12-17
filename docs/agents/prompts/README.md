# Prompts and issue notes

Any worker can get any issue, so the task itself is the GitHub issue, and [BLUEPRINT.md](../BLUEPRINT.md) says how to do it.

## Issue notes: `issues/<number>.md`

One optional file per issue, for whoever works on it. Write one only when the issue is not enough: a known trap, a decision made after the issue was written, the state of unfinished work, or a fix round. Most issues have none.

- Write it for any worker: name the issue, files and commits, not a tool.
- Keep the issue's text in the issue; the file holds only what is extra.
- The controller writes it (Claude, or whoever the owner names). A worker proposes a note in their report.
- The repository is public: no keys, `.env` contents or personal data.

## Worker prompts before 17 December 2026 (history)

The folders `codex/` and `copilot/` hold the prompts sent to one named worker. All are done; new prompts do not go there.

| Prompt | Worker / where it works | Issues | State |
|---|---|---|---|
| `copilot/copilot-60-fix-round-1.md` | Copilot, `agentos-m251-04` | #60 | Done in e323bd9; accepted. #60 closed, PR #100. |
| `copilot/copilot-59-resume.md` | Copilot, `agentos-m251-03` | #59 | Done in 21f49c5 (with one more fix round sent in chat); accepted. #59 closed, PR #99. |
| `copilot/copilot-60-openai-key-redaction.md` | Copilot, `agentos-m251-04` | #60 | Done; see fix round 1. |
| `copilot/copilot-59-package-format-v1alpha2.md` | Copilot, `agentos-m251-03` | #59 | Done; see the resume prompt. |
| `codex/codex-61-docker-endpoint-discovery.md` | Codex, `agentos-cpp-05` | #61 | Done in 1eebd1f (with one fix round sent in chat); accepted. #61 closed, PR #101. Windows hand check outstanding (owner). |
| `m2.5-feedback-agent-implement.md` | `agentos-m2.5` | #33–#42 | Done; merged in PR #44. |
| `codex/codex-6-fix-round-2.md` | Codex, `agentos-m2.2-lifecycle` | #6 | Done in 2eca27f; accepted. |
| `codex/codex-5-6-fix-round-1.md` | Codex, `agentos-m2.2-lifecycle` | #5, #6 | Done in d8d5794; accepted. #5 and #6 closed. |
| `copilot/copilot-4-8-fix-round-1.md` | Copilot, `agentos-m2.2-adapter` | #4, #8 | Done in 514df6f, 5eaf5f1; accepted. Real call and probe passed; #4, #8 closed. |
| `copilot/copilot-21-fix-commit-m2.4-plan.md` | Copilot, new chat; commits in `agentos-m2.4` | #21 | Done in 9fd127d; accepted. #21 closed. |
| `codex/codex-9-fix-commit-m2.3-plan.md` | Codex, new chat; commits in `agentos-m2.3` | #9 | Done in 5b18648; accepted. #9 closed. |
| `codex/codex-9-revise-m2.3-plan.md` | Codex, in `AI System` | #9 | Done on 2026-12-16 (fixes 1–20 applied to the draft); reviewed, corrections in the prompt above. |

The two build prompts named `.LATER.md` are also done: `codex/codex-m2.3-implement.LATER.md` (#10–#20) and `copilot/copilot-m2.4-implement.LATER.md` (#22–#29), both merged into `main`.

## Old prompts

Prompts already sent, superseded or duplicated were moved on 2026-12-16 to `AI System/.superpowers/archive/2026-12-16/` (local, git-ignored), together with a list of where each came from. Some prompts above still read inputs from `.superpowers/` (plan drafts, fix lists, report folders); those paths are unchanged and still valid.
