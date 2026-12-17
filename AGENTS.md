# Instructions for coding agents

For every coding agent that builds this repo: Claude, Codex, GitHub Copilot, OpenCode or any other. ("Agent" in `GLOSSARY.md` is a product term; here it means you.)

## Before you start
- **Read `docs/agents/BLUEPRINT.md` first, before any code or task.** It teaches you the codebase and says how to build, take over, review and finish work.
- **The owner gives you a task (`M2.6`) or a GitHub issue number.** The blueprint lists which issues each task covers; `python3 scripts/tasks.py` shows their status. Any worker can get any of them. Without one, show the owner what is ready and ask.
- **You keep the status of your issues right on GitHub**, from start to finish, as the blueprint says.
- Extra notes for an issue, only when needed: `docs/agents/prompts/issues/<number>.md`. If your branch does not have the file yet, read it with `git show origin/main:<path>`.
- Product text uses the words in `GLOSSARY.md` ("Specialist", "Session", "Pillar").
- GitHub issue commands and who closes issues: `docs/agents/issue-tracker.md`. Domain docs and ADRs: `docs/agents/domain.md`.

## While you work
- Work in the issue's own worktree and branch. Paths in an issue or prompt are relative to that worktree unless written as absolute.
- Test first. `bash scripts/check.sh tests/unit` exits 0 before each commit, and the full `bash scripts/check.sh` exits 0 before you report.
- The owner runs every real-model call and container probe and keeps `.env` and API keys to themself.
- The owner pushes. Leave every branch local.
- `.superpowers/` is Claude's git-ignored scratch space. Read from it only when your prompt names a file there.

## When you finish
Reply with your report in the chat, in the blueprint's report format. The owner passes it to a reviewer: any worker who did not write the code.
