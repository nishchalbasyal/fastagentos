"""Durable host-session lifecycle implementation."""

import asyncio
import re
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast, get_args

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.core.clock import utc_now
from agentos.core.errors import AgentOSError
from agentos.core.ids import new_id
from agentos.infrastructure.events import Event, EventBus, EventTransaction
from agentos.infrastructure.runtime import (
    AgentRuntime,
    RuntimeFeature,
    RuntimeRequest,
    RuntimeResult,
    TextDelta,
    UsageUpdate,
)
from agentos.infrastructure.storage.postgres.models import CheckpointRow, SessionRow
from agentos.pillars.session_manager.interface import (
    CheckpointId,
    CheckpointReason,
    RecoveryOutcome,
    SessionHandle,
    SessionResult,
    SessionSpec,
    SessionView,
    WorkspaceSnapshotter,
)

_CHECKPOINT_REASONS = frozenset(get_args(CheckpointReason))
_SAFE_REASON = re.compile(r"[a-z][a-z0-9_]*(?::[A-Za-z][A-Za-z0-9_]*)?\Z")
_SAFE_ERROR_KIND = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


@dataclass
class _RunState:
    cost_usd: Decimal = Decimal(0)
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    text_chunks: list[str] = field(default_factory=list)
    started: bool = False


async def _completed_result(result: SessionResult) -> SessionResult:
    return result


class SessionManager:
    def __init__(
        self,
        runtime: AgentRuntime,
        session_factory: async_sessionmaker[AsyncSession],
        event_bus: EventBus,
        sessions_root: Path,
        snapshotter: WorkspaceSnapshotter | None = None,
    ) -> None:
        self._runtime = runtime
        self._session_factory = session_factory
        self._event_bus = event_bus
        self._sessions_root = Path(sessions_root)
        self._snapshotter = snapshotter
        self._tasks: dict[uuid.UUID, asyncio.Task[SessionResult]] = {}
        self._states: dict[uuid.UUID, _RunState] = {}

    async def start(self, spec: SessionSpec) -> SessionHandle:
        if spec.role == "worker" and spec.agent_instance_id is None:
            raise AgentOSError("A worker Session requires agent_instance_id")

        missing = self._missing_capabilities(spec)
        if missing:
            return await self._refuse(spec, missing)

        session_id = new_id()
        async with self._event_bus.transaction() as tx:
            tx.session.add(
                SessionRow(
                    id=session_id,
                    project_id=spec.project_id,
                    task_id=spec.task_id,
                    agent_instance_id=spec.agent_instance_id,
                    role=spec.role,
                    status="starting",
                    model=spec.model,
                    max_turns=spec.max_turns,
                    budget_usd=spec.budget_usd,
                    spent_usd=Decimal(0),
                    turns=0,
                    input_tokens=0,
                    output_tokens=0,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    workspace_id=spec.workspace_id,
                    provider=self._runtime.provider_id,
                    runtime=self._runtime.runtime_id,
                    started_at=utc_now(),
                )
            )
            await tx.record(
                self._event(
                    "session.started",
                    project_id=spec.project_id,
                    task_id=spec.task_id,
                    agent_instance_id=spec.agent_instance_id,
                    session_id=session_id,
                    payload={"session_id": str(session_id), "role": spec.role},
                )
            )

        state = _RunState()
        self._states[session_id] = state
        task = asyncio.create_task(self._run_session(session_id, spec, state))
        self._tasks[session_id] = task
        return SessionHandle(session_id=session_id)

    def _missing_capabilities(self, spec: SessionSpec) -> list[str]:
        required_features: set[RuntimeFeature] = set(spec.required_features)
        if spec.output_schema is not None:
            required_features.add("structured_output")
        required_features.add("hard_budget")

        capabilities = self._runtime.capabilities
        missing: list[str] = []
        for feature in sorted(required_features):
            if not capabilities.supports(feature):
                missing.append(feature)
        if not capabilities.runs_in("host"):
            missing.append("host")
        if self._runtime.provider_id not in capabilities.providers:
            missing.append(f"provider:{self._runtime.provider_id}")
        return sorted(missing)

    async def _refuse(self, spec: SessionSpec, missing: list[str]) -> SessionHandle:
        session_id = new_id()
        reason = f"unsupported_runtime_capability:{','.join(missing)}"
        now = utc_now()
        result = SessionResult(
            status="failed",
            cost_usd=Decimal(0),
            turns=0,
            failure_reason=reason,
            provider=self._runtime.provider_id,
            runtime=self._runtime.runtime_id,
        )
        async with self._event_bus.transaction() as tx:
            row = SessionRow(
                id=session_id,
                project_id=spec.project_id,
                task_id=spec.task_id,
                agent_instance_id=spec.agent_instance_id,
                role=spec.role,
                status="failed",
                model=spec.model,
                max_turns=spec.max_turns,
                budget_usd=spec.budget_usd,
                spent_usd=Decimal(0),
                turns=0,
                input_tokens=0,
                output_tokens=0,
                cache_read_tokens=0,
                cache_write_tokens=0,
                workspace_id=spec.workspace_id,
                provider=self._runtime.provider_id,
                runtime=self._runtime.runtime_id,
                failure_reason=reason,
                started_at=now,
                ended_at=now,
            )
            tx.session.add(row)
            await tx.record(self._terminal_event(row, reason, None, Decimal(0), 0))
        self._tasks[session_id] = asyncio.create_task(_completed_result(result))
        return SessionHandle(session_id=session_id)

    async def wait(self, session_id: uuid.UUID) -> SessionResult:
        task = self._tasks.get(session_id)
        if task is None:
            raise AgentOSError("Session was not started by this manager")
        return await asyncio.shield(task)

    async def interrupt(self, session_id: uuid.UUID, reason: str) -> None:
        terminal_reason = self._normalise_reason(reason)
        state = self._states.get(session_id, _RunState())
        requested = SessionResult(
            status="interrupted",
            cost_usd=state.cost_usd,
            turns=state.turns,
            failure_reason=terminal_reason,
            input_tokens=state.input_tokens,
            output_tokens=state.output_tokens,
            cache_read_tokens=state.cache_read_tokens,
            cache_write_tokens=state.cache_write_tokens,
        )
        async with self._event_bus.transaction() as tx:
            updated, _ = await self._write_terminal(tx, session_id, requested, terminal_reason)

        if updated:
            task = self._tasks.get(session_id)
            running_state = self._states.get(session_id)
            if (
                task is not None
                and not task.done()
                and running_state is not None
                and running_state.started
            ):
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    async def checkpoint(self, session_id: uuid.UUID, reason: CheckpointReason) -> CheckpointId:
        if reason not in _CHECKPOINT_REASONS:
            raise AgentOSError("Unknown checkpoint reason")

        async with self._session_factory() as session:
            row = await session.get(SessionRow, session_id)
            if row is None:
                raise AgentOSError("Session not found")
            workspace_id = row.workspace_id
        if workspace_id is not None and self._snapshotter is None:
            raise AgentOSError("A workspace checkpoint requires a snapshotter")

        snapshot_commit = None
        if workspace_id is not None and self._snapshotter is not None:
            snapshot_commit = await self._snapshotter.snapshot(
                workspace_id, f"checkpoint: {reason}"
            )

        checkpoint_id = new_id()
        async with self._event_bus.transaction() as tx:
            row = await self._locked_session(tx, session_id)
            latest_seq = await tx.session.scalar(
                select(CheckpointRow.seq)
                .where(CheckpointRow.session_id == session_id)
                .order_by(CheckpointRow.seq.desc())
                .limit(1)
            )
            tx.session.add(
                CheckpointRow(
                    id=checkpoint_id,
                    session_id=session_id,
                    seq=(latest_seq or 0) + 1,
                    reason=reason,
                    runtime_session_ref=row.runtime_session_ref,
                    transcript_ref="transcript.jsonl",
                    snapshot_commit=snapshot_commit,
                    progress={
                        "steps_done": [],
                        "next_step": "continue",
                        "notes": "progress saved",
                    },
                    cost_usd=row.spent_usd,
                    turns=row.turns,
                )
            )
            await tx.record(
                self._event_for_row(
                    "session.checkpointed",
                    row,
                    {
                        "session_id": str(row.id),
                        "role": row.role,
                        "checkpoint_id": str(checkpoint_id),
                        "reason": reason,
                    },
                )
            )
        return checkpoint_id

    async def suspend(self, session_id: uuid.UUID, reason: str) -> CheckpointId:
        async with self._session_factory() as session:
            if await session.get(SessionRow, session_id) is None:
                raise AgentOSError("Session not found")
        checkpoint_id = await self.checkpoint(session_id, "suspend")
        await self.interrupt(session_id, reason)
        return checkpoint_id

    async def recover_interrupted(self) -> list[RecoveryOutcome]:
        async with self._session_factory() as session:
            session_ids = list(
                (
                    await session.scalars(
                        select(SessionRow.id).where(SessionRow.status.in_(("starting", "active")))
                    )
                ).all()
            )

        outcomes: list[RecoveryOutcome] = []
        async with self._event_bus.transaction() as tx:
            for session_id in session_ids:
                task = self._tasks.get(session_id)
                if task is not None and not task.done():
                    continue
                requested = SessionResult(
                    status="interrupted",
                    cost_usd=Decimal(0),
                    turns=0,
                    failure_reason="stale_session",
                )
                updated, _ = await self._write_terminal(tx, session_id, requested, "stale_session")
                if updated:
                    outcomes.append(RecoveryOutcome(session_id=session_id))
        return outcomes

    async def session_view(self, session_id: uuid.UUID) -> SessionView:
        async with self._session_factory() as session:
            row = await session.get(SessionRow, session_id)
            if row is None:
                raise AgentOSError("Session not found")
            return SessionView(
                session_id=row.id,
                status=row.status,
                role=row.role,
                cost_usd=row.spent_usd,
                turns=row.turns,
                input_tokens=row.input_tokens,
                output_tokens=row.output_tokens,
                cache_read_tokens=row.cache_read_tokens,
                cache_write_tokens=row.cache_write_tokens,
                provider=row.provider,
                runtime=row.runtime,
                runtime_session_ref=row.runtime_session_ref,
            )

    async def _run_session(
        self, session_id: uuid.UUID, spec: SessionSpec, state: _RunState
    ) -> SessionResult:
        state.started = True
        session_dir = self._sessions_root / "sessions" / str(session_id)
        request = RuntimeRequest(
            prompt=spec.prompt,
            system_prompt=spec.system_prompt,
            model=spec.model,
            output_schema=spec.output_schema,
            max_turns=spec.max_turns,
            max_budget_usd=spec.budget_usd,
            provider=self._runtime.provider_id,
            runtime=self._runtime.runtime_id,
            state_dir=session_dir / self._runtime.runtime_id,
            cwd=session_dir,
            resume_ref=None,
        )
        try:
            async with self._event_bus.transaction() as tx:
                row = await self._locked_session(tx, session_id)
                latest_checkpoint = await tx.session.scalar(
                    select(CheckpointRow.id)
                    .where(CheckpointRow.session_id == session_id)
                    .order_by(CheckpointRow.seq.desc())
                    .limit(1)
                )
                if row.status not in {"starting", "active"}:
                    return self._result_from_row(row, latest_checkpoint)
                row.status = "active"
            try:
                result = await asyncio.wait_for(
                    self._consume_runtime(request, state), timeout=spec.timeout_s
                )
            except TimeoutError:
                result = SessionResult(
                    status="timed_out",
                    cost_usd=state.cost_usd,
                    turns=state.turns,
                    failure_reason="timeout",
                    input_tokens=state.input_tokens,
                    output_tokens=state.output_tokens,
                    cache_read_tokens=state.cache_read_tokens,
                    cache_write_tokens=state.cache_write_tokens,
                )
            terminal_reason = self._reason_for_result(result)
            async with self._event_bus.transaction() as tx:
                _, final_result = await self._write_terminal(
                    tx, session_id, result, terminal_reason
                )
            return final_result
        except asyncio.CancelledError:
            cancelled = SessionResult(
                status="interrupted",
                cost_usd=state.cost_usd,
                turns=state.turns,
                failure_reason="cancelled",
                input_tokens=state.input_tokens,
                output_tokens=state.output_tokens,
                cache_read_tokens=state.cache_read_tokens,
                cache_write_tokens=state.cache_write_tokens,
            )
            async with self._event_bus.transaction() as tx:
                _, final_result = await self._write_terminal(tx, session_id, cancelled, "cancelled")
            return final_result

    async def _consume_runtime(self, request: RuntimeRequest, state: _RunState) -> SessionResult:
        try:
            async for event in self._runtime.run(request):
                if isinstance(event, TextDelta):
                    state.text_chunks.append(event.text)
                elif isinstance(event, UsageUpdate):
                    state.cost_usd = event.cost_usd
                    state.turns = event.turns
                    state.input_tokens = event.input_tokens
                    state.output_tokens = event.output_tokens
                    state.cache_read_tokens = event.cache_read_tokens
                    state.cache_write_tokens = event.cache_write_tokens
                else:
                    result = event
                    return SessionResult(
                        status=self._status_for_runtime(result),
                        structured_output=result.structured_output,
                        final_text=result.final_text or "".join(state.text_chunks) or None,
                        cost_usd=result.cost_usd,
                        turns=result.turns,
                        failure_reason=self._runtime_failure_reason(result),
                        runtime_session_ref=result.runtime_session_ref,
                        input_tokens=result.input_tokens,
                        output_tokens=result.output_tokens,
                        cache_read_tokens=result.cache_read_tokens,
                        cache_write_tokens=result.cache_write_tokens,
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return SessionResult(
                status="failed",
                final_text="".join(state.text_chunks) or None,
                cost_usd=state.cost_usd,
                turns=state.turns,
                failure_reason=f"runtime_error:{type(exc).__name__}",
                input_tokens=state.input_tokens,
                output_tokens=state.output_tokens,
                cache_read_tokens=state.cache_read_tokens,
                cache_write_tokens=state.cache_write_tokens,
            )

        return SessionResult(
            status="failed",
            final_text="".join(state.text_chunks) or None,
            cost_usd=state.cost_usd,
            turns=state.turns,
            failure_reason="runtime_error",
            input_tokens=state.input_tokens,
            output_tokens=state.output_tokens,
            cache_read_tokens=state.cache_read_tokens,
            cache_write_tokens=state.cache_write_tokens,
        )

    async def _write_terminal(
        self,
        tx: EventTransaction,
        session_id: uuid.UUID,
        result: SessionResult,
        reason: str,
    ) -> tuple[bool, SessionResult]:
        row = await self._locked_session(tx, session_id)
        latest_checkpoint = await tx.session.scalar(
            select(CheckpointRow.id)
            .where(CheckpointRow.session_id == session_id)
            .order_by(CheckpointRow.seq.desc())
            .limit(1)
        )
        if row.status not in {"starting", "active"}:
            return False, self._result_from_row(row, latest_checkpoint)

        row.status = result.status
        row.failure_reason = result.failure_reason
        row.spent_usd = result.cost_usd
        row.turns = result.turns
        row.runtime_session_ref = result.runtime_session_ref
        row.structured_output = cast(dict[str, object] | None, result.structured_output)
        row.input_tokens = result.input_tokens
        row.output_tokens = result.output_tokens
        row.cache_read_tokens = result.cache_read_tokens
        row.cache_write_tokens = result.cache_write_tokens
        row.ended_at = utc_now()

        await tx.record(
            self._terminal_event(row, reason, latest_checkpoint, result.cost_usd, result.turns)
        )
        return True, result.model_copy(
            update={
                "checkpoint_id": latest_checkpoint,
                "provider": row.provider,
                "runtime": row.runtime,
            }
        )

    async def _locked_session(self, tx: EventTransaction, session_id: uuid.UUID) -> SessionRow:
        row = await tx.session.scalar(
            select(SessionRow).where(SessionRow.id == session_id).with_for_update()
        )
        if row is None:
            raise AgentOSError("Session not found")
        return row

    def _result_from_row(self, row: SessionRow, checkpoint_id: uuid.UUID | None) -> SessionResult:
        if row.status == "abandoned":
            status: Literal[
                "completed", "failed", "timed_out", "budget_exhausted", "interrupted"
            ] = "failed"
            failure_reason: str | None = "abandoned"
        else:
            status = cast(
                Literal["completed", "failed", "timed_out", "budget_exhausted", "interrupted"],
                row.status,
            )
            failure_reason = row.failure_reason
        return SessionResult(
            status=status,
            structured_output=row.structured_output,
            cost_usd=row.spent_usd,
            turns=row.turns,
            checkpoint_id=checkpoint_id,
            failure_reason=failure_reason,
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            cache_read_tokens=row.cache_read_tokens,
            cache_write_tokens=row.cache_write_tokens,
            runtime_session_ref=row.runtime_session_ref,
            provider=row.provider,
            runtime=row.runtime,
        )

    def _event(
        self,
        event_type: str,
        *,
        project_id: uuid.UUID,
        task_id: uuid.UUID | None,
        agent_instance_id: uuid.UUID | None,
        session_id: uuid.UUID,
        payload: dict[str, object],
    ) -> Event:
        return Event(
            type=event_type,
            actor="session_manager",
            project_id=project_id,
            task_id=task_id,
            agent_instance_id=agent_instance_id,
            session_id=session_id,
            payload=payload,
        )

    def _event_for_row(self, event_type: str, row: SessionRow, payload: dict[str, object]) -> Event:
        return self._event(
            event_type,
            project_id=row.project_id,
            task_id=row.task_id,
            agent_instance_id=row.agent_instance_id,
            session_id=row.id,
            payload=payload,
        )

    def _terminal_event(
        self,
        row: SessionRow,
        reason: str,
        checkpoint_id: uuid.UUID | None,
        cost_usd: Decimal,
        turns: int,
    ) -> Event:
        return self._event_for_row(
            f"session.{row.status}",
            row,
            {
                "session_id": str(row.id),
                "role": row.role,
                "status": row.status,
                "reason": reason,
                "checkpoint_id": str(checkpoint_id) if checkpoint_id else None,
                "cost_usd": str(cost_usd),
                "turns": turns,
            },
        )

    def _status_for_runtime(
        self, result: RuntimeResult
    ) -> Literal["completed", "failed", "budget_exhausted"]:
        if result.status == "completed":
            return "completed"
        if result.status == "budget_exhausted":
            return "budget_exhausted"
        return "failed"

    def _runtime_failure_reason(self, result: RuntimeResult) -> str | None:
        if result.status == "completed":
            return None
        if result.status == "budget_exhausted":
            return "budget_exhausted"
        if result.status == "max_turns":
            return "max_turns"
        if result.error_kind and _SAFE_ERROR_KIND.fullmatch(result.error_kind):
            return f"runtime_error:{result.error_kind}"
        return "runtime_error"

    def _reason_for_result(self, result: SessionResult) -> str:
        if result.status == "completed":
            return "completed"
        if result.status == "budget_exhausted":
            return "cost_limit_reached"
        if result.status == "timed_out":
            return "timeout"
        if result.status == "interrupted":
            return self._normalise_reason(result.failure_reason or "interrupted")
        return result.failure_reason or "runtime_error"

    def _normalise_reason(self, reason: str) -> str:
        if _SAFE_REASON.fullmatch(reason):
            return reason
        return "interrupted"
