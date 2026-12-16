# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root.
- **`docs/decisions/`**: the ADRs. Read the ones that touch the area you're about to work in.

If either is missing, proceed silently. Don't flag its absence or suggest creating it upfront; `/domain-modeling` adds terms and ADRs only when they are actually resolved.

## File structure (single-context)

```
/
├── GLOSSARY.md
├── docs/decisions/
│   ├── README.md
│   ├── 0001-modular-monolith.md
│   └── …
└── backend/
```

## ADRs are never deleted

ADRs live only in `docs/decisions/`; never create `docs/adr/`. They are immutable once accepted. To change a decision, add a new ADR that supersedes it and update the old one's status line to "Superseded by NNNN" (see `docs/decisions/README.md`). Never delete an ADR. This overrides any skill text that says otherwise.

## Use the glossary's vocabulary

When your output names a domain concept (an issue title, a test name, a proposal), use the term as `GLOSSARY.md` defines it, and avoid the synonyms it marks _Avoid_. If a concept you need isn't in the glossary, either you're inventing language the project doesn't use, or there's a real gap: note it for `/domain-modeling`.

## Flag ADR conflicts

If your output contradicts an existing ADR, say so explicitly rather than silently overriding it:

> _Contradicts ADR-0003 (Claude Agent SDK behind an AgentRuntime adapter), but worth reopening because…_
