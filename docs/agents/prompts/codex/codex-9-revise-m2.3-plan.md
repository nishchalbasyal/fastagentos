You are revising the implementation-plan draft you wrote for the AgentOS repo at "/Users/nishchalbasyal/code/AI System". A reviewer checked it; the owner approved all decisions.

Read first, before anything else:
1. GLOSSARY.md at the repo root. Use its words: "Specialist", never "worker", in product text.
2. The spec, docs/superpowers/specs/2026-12-16-first-three-pillars-spec.md: what your Pillar must do. Its Acceptance section lists the Friday demo minimum.
3. Your GitHub issues at https://github.com/nishchalbasyal/fastagentos/issues: #9–#20 (M2.3, Codex). Work them in order; each issue's acceptance criteria are your definition of done. Never create, edit, comment on or close GitHub issues. Report in your task report; the controller closes them.

Draft: `.superpowers/plan-drafts/2026-12-15-m2.3-multiagent-manager.md` — your fix list: `.superpowers/parallel-dev/reports/fixes-for-chatgpt-m2.3.md`

Read first: the fix list, then `docs/agents/contract.md` (all of it, especially §7 amendments A1–A16, which override anything older), then your draft.
Rules: edit only the draft file. No code. No git command that changes anything. Do not run tests, scripts, alembic or docker. Never open or print `.env`. Never connect to a database. Do not read `.superpowers/sdd/`. Every Blocking and Important fix must be applied; if you cannot apply one, say why — do not silently skip it. Keep the plan's format. You will execute this plan yourself later, so split any task that is too big for one sitting, and give every task exact file paths, exact test names and expected results.
When finished, reply with the path and one line per fix number: "applied" or "not applied — <reason>".
