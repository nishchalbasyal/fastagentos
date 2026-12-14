# 0004. Deterministic orchestration: models propose, code decides

- Status: Accepted
- Date: 2026-12-14

## Context

The brief asks for a custom Python state machine for orchestration. A Master Agent must plan, delegate, monitor and evaluate. An LLM deciding every transition is not reproducible, is hard to recover after a crash, and is vulnerable to prompt injection. The SDK offers built-in subagents (the `agents` option), but they share the parent session's budget and permissions, return only their final message to the parent, and have no persistent identity.

## Decision

- The Master Agent's `ProjectStateMachine` and `tick()` are deterministic code over state stored in PostgreSQL ([CORE_PILLARS.md §5](../CORE_PILLARS.md#5-master-agent)).
- Language models are used only where judgement is needed:
  - discovery questions, the plan draft and re-plans (Master Agent);
  - acceptance review (Feedback Agent);
  - the work itself (specialist workers).
- Each model call returns structured output (`output_format` JSON schema), which is validated by Pydantic and by domain rules (DAG, known roles, limits) before it can change state.
- Every state transition and its event are written in one database transaction.
- Each specialist runs as its own SDK session with its own identity, grant, budget and container. SDK subagents are **not** used to implement the workforce. A specialist may still use SDK subagents internally for its own sub-steps, within its own budget and grant.

## Consequences

- Reproducible, testable, recoverable orchestration. `tick()` is unit-testable as a pure function.
- Per-agent approval, evaluation, cost and experience tracking become possible.
- More code to write than "let the model orchestrate", in exchange for control.

## Alternatives considered

- **LLM-driven orchestration.** Rejected: non-deterministic, unrecoverable, injection-prone, and against the brief.
- **SDK subagents as the workforce.** Rejected for the reasons in Context.
- **A workflow engine (Temporal and similar).** Rejected: an extra service, and over-sized for one machine.
