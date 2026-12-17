You are implementing GitHub issue #59, "Agent package format v1alpha2", for AgentOS (repo `nishchalbasyal/fastagentos`, public). It is ticket 03 of the Desktop Beta breakdown (spec: issue #56). The issue is your requirements: https://github.com/nishchalbasyal/fastagentos/issues/59

Other work waits on this ticket (#63 Planning and #67 Starter Specialists), so keep the change tight and finish it.

## Goal
An Agent package can declare `capabilities`, a list of `compatibility.runtimes`, and an optional default workflow, with workflows that may say what they apply to. Packages in the old v1alpha1 format still install: their role becomes their only capability and their runtime becomes a one-item list.

## Acceptance criteria (your definition of done)
- [ ] A v1alpha2 package and a v1alpha1 package both validate and install
- [ ] A v1alpha2 package without `capabilities` is rejected with a reason
- [ ] A capability outside the curated vocabulary installs with a warning (not an error)
- [ ] `docs/AGENT_PACKAGE_SPEC.md` documents v1alpha2 and the v1alpha1 compatibility rule
- [ ] Windows note: do NOT change the `O_NOFOLLOW` / `O_DIRECTORY` handling in the package code; issue #48 changes that after this ticket merges

The meaning of "Capability" comes from ADR 0016 (read below). The ADR names a curated, flat vocabulary but no list exists yet. Create it as one constant (a `frozenset[str]`) in one new module under `backend/agentos/services/packages/`, small (about 15–25 tags), lowercase kebab-case, no synonyms. Start from the ADR's examples (`react`, `api-design`, `testing`) and what `agent_templates/frontend-developer/` needs, and add only broad, common skills (e.g. `python`, `typescript`, `frontend`, `backend`, `database`, `code-review`, `documentation`, `debugging`, `devops`). Do not build a hierarchy. List the final tags in your report: the owner reviews the vocabulary.

## Setup (once)
Run in a terminal:
```
git -C "/Users/nishchalbasyal/code/AI System" fetch origin
git -C "/Users/nishchalbasyal/code/AI System" worktree add ../agentos-m251-03 -b m251/03-package-format-v1alpha2 origin/main
cd /Users/nishchalbasyal/code/agentos-m251-03
export AGENTOS_TEST_COMPOSE_PROJECT=agentos-test-m251-03 AGENTOS_TEST_DB_PORT=55446 AGENTOS_VERIFY_COMPOSE_PROJECT=agentos-verify-m251-03 AGENTOS_VERIFY_DB_PORT=55456
```
Work only in `/Users/nishchalbasyal/code/agentos-m251-03`. Run every test and `scripts/check.sh` only with those four variables set.

## Read first, in this order
1. `AGENTS.md`
2. `GLOSSARY.md` (use its words: Project, Plan, Task, Specialist, Session, Workforce, Capability, Delivery; "Specialist", never "worker", in product text)
3. `docs/decisions/0016-capability-based-workforce.md`
4. `docs/AGENT_PACKAGE_SPEC.md`
5. `backend/agentos/services/packages/`
6. `agent_templates/frontend-developer/`

## You may create or change only
- `backend/agentos/services/packages/**`
- `docs/AGENT_PACKAGE_SPEC.md`
- `agent_templates/**` (to add one v1alpha2 example; keep the existing v1alpha1 template unchanged so it keeps proving compatibility)
- `tests/unit/services/packages/**`
- `docs/IMPLEMENTATION_STATUS.md` (one line, at the end)

Anything else: stop and say why in your report. Never touch `pyproject.toml`, `uv.lock` or migrations, and never import another Pillar's internals.

## How to work, in small commits
1. Tests first for each criterion (v1alpha2 valid, v1alpha1 still valid and converted, missing `capabilities` rejected with a reason, unknown capability warns). Run them; they must fail for the expected reason. Save the output.
2. Implement. Run the targeted tests (pass), then `bash scripts/check.sh` (must exit 0). Save the output.
3. Commit on `m251/03-package-format-v1alpha2` only, files staged by name, conventional messages ending `(#59)`, e.g. `feat(packages): v1alpha2 manifest with capabilities (#59)`.
4. Then the docs commit: `docs/AGENT_PACKAGE_SPEC.md`, the example template, and `docs/IMPLEMENTATION_STATUS.md`.

## Hard rules
- Never open, print or copy any `.env`. Never use or ask for an API key. No real-model calls.
- Never edit files in `/Users/nishchalbasyal/code/AI System`. Never touch the developer database (`agentos-postgres-1`) or another worktree's test stack.
- No push, no merge, no amend, no force. The owner pushes and opens the PR.
- Never create, edit, comment on or close GitHub issues.
- If the ADR, the spec doc and the code disagree, or a test fails and you cannot see why after two attempts: stop and report it with the output. Do not improvise.

## Report (reply in chat when done, no report file)
1. "#59 done" and the commit ids
2. every file changed
3. the test names you added; RED result (failing count and reason) and GREEN result (passing count)
4. the last lines of `scripts/check.sh` output and its exit code
5. the acceptance criteria above, each ticked or explained
6. the final v1alpha2 manifest shape (a short YAML example), the exact v1alpha1 → v1alpha2 conversion rule you implemented, and the full capability vocabulary you added
7. a ready-to-paste PR description: title, "Closes #59", files changed, commands run and results, criteria ticked
8. anything you were unsure about
