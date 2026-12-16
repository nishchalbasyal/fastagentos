"""Durable host-session lifecycle implementation."""

import asyncio
import uuid
from contextlib import suppress
from decimal import Decimal
from pathlib import Path
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.core.clock import utc_now
from agentos.core.errors import AgentOSError
from agentos.core.ids import new_id
from agentos.infrastructure.events import Event, EventBus
from agentos.infrastructure.runtime import (
    AgentRuntime,
    RuntimeRequest,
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


class SessionManager:
    def __init__(
        self,
        runtime: AgentRuntime,
        session_factory: async_sessionmaker[AsyncSession],
        event_bus: EventBus | None = None,
        sessions_root: Path | None = None,
        snapshotter: WorkspaceSnapshotter | None = None,
        *,
        bus: EventBus | None = None,
        root: Path | None = None,
    ) -> None:
        resolved_bus = event_bus or bus
        resolved_root = sessions_root or root
        if resolved_bus is None:
            raise AgentOSError("event_bus is required")
        if resolved_root is None:
            raise AgentOSError("sessions_root is required")
        self._runtime = runtime
        self._session_factory = session_factory
        self._event_bus = resolved_bus
        self._sessions_root = Path(resolved_root)
        self._snapshotter = snapshotter
        self._running: dict[uuid.UUID, asyncio.Task[SessionResult]] = {}
        self._specs: dict[uuid.UUID, SessionSpec] = {}

    async def start(self, spec: SessionSpec) -> SessionHandle:
        if spec.role == "worker" and spec.agent_instance_id is None:
            raise AgentOSError("A worker Session requires agent_instance_id")
        session_id = new_id()
        if spec.budget_usd <= 0:
            raise AgentOSError("budget_usd must be positive")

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
                    started_at=utc_now(),
                )
            )
            await tx.record(
                self._event(
                    "session.started",
                    spec,
                    session_id,
                    {},
                )
            )
        self._specs[session_id] = spec
        return SessionHandle(session_id=session_id)

    async def wait(self, session_id: uuid.UUID) -> SessionResult:
        async with self._session_factory() as read_session:
            spec_row = await read_session.get(SessionRow, session_id)
            if spec_row is None:
                raise AgentOSError("Session not found")
            spec = self._specs.get(session_id) or self._spec_from_row(spec_row)

        async with self._event_bus.transaction() as tx:
            active_row = await tx.session.get(SessionRow, session_id)
            if active_row is None:
                raise AgentOSError("Session not found")
            active_row.status = "active"

        request = RuntimeRequest(
            prompt=spec.prompt,
            system_prompt=spec.system_prompt,
            model=spec.model,
            output_schema=spec.output_schema,
            max_turns=spec.max_turns,
            max_budget_usd=spec.budget_usd,
            config_dir=self._sessions_root / "sessions" / str(session_id) / "claude",
            cwd=self._sessions_root / "sessions" / str(session_id),
            resume_sdk_session_id=spec_row.sdk_session_id,
        )

        result = await self._consume(session_id, spec, request)

        if result.status == "completed":
            status = "completed"
            failure_reason = None
            reason = "completed"
        elif result.status == "budget_exhausted":
            status = "budget_exhausted"
            failure_reason = "budget_exhausted"
            reason = "cost_limit_reached"
        elif result.status == "timed_out":
            status = "timed_out"
            failure_reason = "timeout"
            reason = "timeout"
        elif result.status == "interrupted":
            status = "interrupted"
            failure_reason = None
            reason = "interrupted"
        else:
            status = "failed"
            failure_reason = result.failure_reason or "runtime_error"
            reason = failure_reason

        async with self._event_bus.transaction() as tx:
            row = await tx.session.get(SessionRow, session_id)
            if row is None:
                raise AgentOSError("Session not found")
            row.status = status
            row.failure_reason = failure_reason
            row.spent_usd = result.cost_usd
            row.turns = result.turns
            row.structured_output = cast(dict[str, object] | None, result.structured_output)
            row.sdk_session_id = spec_row.sdk_session_id
            row.input_tokens = getattr(result, "input_tokens", 0)
            row.output_tokens = getattr(result, "output_tokens", 0)
            row.cache_read_tokens = getattr(result, "cache_read_tokens", 0)
            row.cache_write_tokens = getattr(result, "cache_write_tokens", 0)
            row.ended_at = utc_now()
            await tx.record(
                self._terminal_event(
                    f"session.{status}",
                    spec,
                    session_id,
                    reason,
                    None,
                    result.cost_usd,
                    result.turns,
                )
            )
        self._running.pop(session_id, None)
        return result

    async def interrupt(self, session_id: uuid.UUID, reason: str) -> None:
        task = self._running.pop(session_id, None)
        if task is not None:
            task.cancel()

        async with self._session_factory() as read_session:
            row = await read_session.get(SessionRow, session_id)
            if row is None:
                raise AgentOSError("Session not found")
            spec = self._spec_from_row(row)
        async with self._event_bus.transaction() as tx:
            row = await tx.session.get(SessionRow, session_id)
            if row is None:
                raise AgentOSError("Session not found")
            if row.status in {"completed", "failed", "timed_out", "budget_exhausted"}:
                return
            row.status = "interrupted"
            await tx.record(
                self._terminal_event(
                    "session.interrupted",
                    spec,
                    session_id,
                    reason,
                    None,
                    row.spent_usd,
                    row.turns,
                )
            )

    async def checkpoint(self, session_id: uuid.UUID, reason: CheckpointReason) -> CheckpointId:
        async with self._session_factory() as read_session:
            row = await read_session.get(SessionRow, session_id)
            if row is None:
                raise AgentOSError("Session not found")
            spec = self._spec_from_row(row)

            latest_seq = await read_session.scalar(
                select(CheckpointRow.seq)
                .where(CheckpointRow.session_id == session_id)
                .order_by(CheckpointRow.seq.desc())
                .limit(1)
            )

        snapshot_commit = None
        if row.workspace_id is not None and self._snapshotter is not None:
            snapshot_commit = await self._snapshotter.snapshot(
                row.workspace_id, f"checkpoint: {reason}"
            )

        checkpoint_id = new_id()
        async with self._event_bus.transaction() as tx:
            tx.session.add(
                CheckpointRow(
                    id=checkpoint_id,
                    session_id=session_id,
                    seq=(latest_seq or 0) + 1,
                    reason=reason,
                    sdk_session_id=row.sdk_session_id,
                    transcript_ref=f"sessions/{session_id}/transcript.jsonl",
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
                self._event(
                    "session.checkpointed",
                    spec,
                    session_id,
                    {"checkpoint_id": str(checkpoint_id), "reason": reason},
                )
            )
        return checkpoint_id

    async def suspend(self, session_id: uuid.UUID, reason: str) -> CheckpointId:
        checkpoint_id = await self.checkpoint(session_id, "suspend")
        await self.interrupt(session_id, reason)
        return checkpoint_id

    async def recover_interrupted(self) -> list[RecoveryOutcome]:
        outcomes: list[RecoveryOutcome] = []
        async with self._event_bus.transaction() as tx:
            rows = (
                (
                    await tx.session.execute(
                        select(SessionRow).where(SessionRow.status.in_(("starting", "active")))
                    )
                )
                .scalars()
                .all()
            )
            for row in rows:
                spec = self._spec_from_row(row)
                row.status = "interrupted"
                row.recovery_count += 1
                await tx.record(
                    self._terminal_event(
                        "session.interrupted",
                        spec,
                        row.id,
                        "stale_session",
                        None,
                        row.spent_usd,
                        row.turns,
                    )
                )
                outcomes.append(RecoveryOutcome(session_id=row.id))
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
            )

    async def _consume(
        self, session_id: uuid.UUID, spec: SessionSpec, request: RuntimeRequest
    ) -> SessionResult:
        cost = Decimal(0)
        turns = 0
        input_tokens = 0
        output_tokens = 0
        cache_read_tokens = 0
        cache_write_tokens = 0
        final_text = None
        sdk_session_id = None
        structured_output = None

        async def consume() -> SessionResult:
            nonlocal cost, turns, input_tokens, output_tokens
            nonlocal cache_read_tokens, cache_write_tokens, final_text
            nonlocal sdk_session_id, structured_output
            async for event in self._runtime.run(request):
                if isinstance(event, TextDelta):
                    final_text = (final_text or "") + event.text
                elif isinstance(event, UsageUpdate):
                    cost = event.cost_usd
                    turns = event.turns
                    input_tokens = event.input_tokens
                    output_tokens = event.output_tokens
                    cache_read_tokens = event.cache_read_tokens
                    cache_write_tokens = event.cache_write_tokens
                else:
                    result = event
                    cost = result.cost_usd
                    turns = result.turns
                    input_tokens = result.input_tokens
                    output_tokens = result.output_tokens
                    cache_read_tokens = result.cache_read_tokens
                    cache_write_tokens = result.cache_write_tokens
                    final_text = result.final_text
                    structured_output = result.structured_output
                    sdk_session_id = result.sdk_session_id
                    if result.status == "completed":
                        return SessionResult(
                            status="completed",
                            structured_output=structured_output,
                            final_text=final_text,
                            cost_usd=cost,
                            turns=turns,
                            input_tokens=input_tokens,
                            output_tokens=output_tokens,
                            cache_read_tokens=cache_read_tokens,
                            cache_write_tokens=cache_write_tokens,
                        )
                    if result.status == "budget_exhausted":
                        return SessionResult(
                            status="budget_exhausted",
                            structured_output=structured_output,
                            final_text=final_text,
                            cost_usd=cost,
                            turns=turns,
                            failure_reason="budget_exhausted",
                            input_tokens=input_tokens,
                            output_tokens=output_tokens,
                            cache_read_tokens=cache_read_tokens,
                            cache_write_tokens=cache_write_tokens,
                        )
                    if result.status == "max_turns":
                        return SessionResult(
                            status="failed",
                            final_text=final_text,
                            cost_usd=cost,
                            turns=turns,
                            failure_reason="max_turns",
                            input_tokens=input_tokens,
                            output_tokens=output_tokens,
                            cache_read_tokens=cache_read_tokens,
                            cache_write_tokens=cache_write_tokens,
                        )
                    failure_reason = (
                        f"runtime_error:{result.error_kind}"
                        if result.error_kind
                        else "runtime_error"
                    )
                    return SessionResult(
                        status="failed",
                        final_text=final_text,
                        cost_usd=cost,
                        turns=turns,
                        failure_reason=failure_reason,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        cache_read_tokens=cache_read_tokens,
                        cache_write_tokens=cache_write_tokens,
                    )
            return SessionResult(
                status="failed",
                final_text=final_text,
                cost_usd=cost,
                turns=turns,
                failure_reason="runtime_error",
            )

        task = asyncio.create_task(consume())
        self._running[session_id] = task
        try:
            return await asyncio.wait_for(asyncio.shield(task), timeout=spec.timeout_s)
        except TimeoutError:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            return SessionResult(
                status="timed_out",
                cost_usd=cost,
                turns=turns,
                failure_reason="timeout",
            )
        except asyncio.CancelledError:
            task.cancel()
            return SessionResult(
                status="interrupted",
                cost_usd=cost,
                turns=turns,
            )
        except Exception as exc:
            task.cancel()
            with suppress(Exception):
                await task
            return SessionResult(
                status="failed",
                cost_usd=cost,
                turns=turns,
                failure_reason=f"runtime_error:{type(exc).__name__}",
            )

    def _spec_from_row(self, row: SessionRow) -> SessionSpec:
        return SessionSpec(
            project_id=row.project_id,
            task_id=row.task_id,
            agent_instance_id=row.agent_instance_id,
            role=row.role,
            prompt="",
            system_prompt="",
            model=row.model or "unknown",
            max_turns=row.max_turns,
            budget_usd=row.budget_usd,
            timeout_s=1,
            workspace_id=row.workspace_id,
        )

    def _event(
        self,
        event_type: str,
        spec: SessionSpec,
        session_id: uuid.UUID,
        payload: dict[str, object],
    ) -> Event:
        return Event(
            type=event_type,
            actor="session_manager",
            project_id=spec.project_id,
            task_id=spec.task_id,
            agent_instance_id=spec.agent_instance_id,
            session_id=session_id,
            payload=payload,
        )

    def _terminal_event(
        self,
        event_type: str,
        spec: SessionSpec,
        session_id: uuid.UUID,
        failure_reason: str,
        checkpoint_id: uuid.UUID | None,
        cost_usd: Decimal,
        turns: int,
    ) -> Event:
        return self._event(
            event_type,
            spec,
            session_id,
            {
                "session_id": str(session_id),
                "role": spec.role,
                "status": event_type.removeprefix("session."),
                "reason": failure_reason,
                "checkpoint_id": str(checkpoint_id) if checkpoint_id else None,
                "cost_usd": str(cost_usd),
                "turns": str(turns),
            },
        )
