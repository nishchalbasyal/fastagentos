# Instructions for coding agents

For the coding agents that build this repo: Claude, Codex, GitHub Copilot and OpenCode. ("Agent" in `GLOSSARY.md` is a product term; here it means you.)

## Before you start
- **17–19 December 2026: take your task from `docs/agents/BLUEPRINT.md`.** Claude is away; that page says what each worker does next, how to review, and who closes issues, and it wins over the rules below where they differ.
- Otherwise your task prompt is in `docs/agents/prompts/<codex|copilot|opencode>/`; `docs/agents/prompts/README.md` says which prompt is current. If your branch does not have the file yet, read it with `git show main:<path>`.
- Binding rules for the parallel M2.2–M2.4 work: `docs/agents/contract.md`.
- Product text uses the words in `GLOSSARY.md` ("Specialist", "Session", "Pillar").
- GitHub issues: `docs/agents/issue-tracker.md`. Builders read issues; Claude, as controller, comments on and closes them.
- Domain docs and ADRs: `docs/agents/domain.md`.

## While you work
- Work in your own worktree and branch. Paths in a prompt are relative to your worktree unless written as absolute.
- Test first, then run `scripts/check.sh` before each commit; it must exit 0.
- The owner runs every real-model call and container probe and keeps `.env` and API keys to themself.
- The owner pushes. Leave every branch local.
- `.superpowers/` is Claude's git-ignored scratch space. Read from it only when your prompt names a file there.

## When you finish
Reply with your report in the chat, in the format your prompt asks for. The owner passes it to Claude, who reviews it against the code and the issue's acceptance criteria.
