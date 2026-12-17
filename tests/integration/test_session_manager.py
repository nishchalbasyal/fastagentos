import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from typing import cast
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.core.errors import AgentOSError
from agentos.core.ids import new_id
from agentos.infrastructure.events import EventBus, EventTransaction
from agentos.infrastructure.runtime import (
    FakeRuntime,
    Hang,
    Raise,
    RuntimeCapabilities,
    RuntimeEvent,
    RuntimeRequest,
    RuntimeResult,
    UsageUpdate,
)
from agentos.infrastructure.storage.postgres.engine import create_engine, create_session_factory
from agentos.infrastructure.storage.postgres.models import (
    AgentInstanceRow,
    AgentRow,
    AgentVersionRow,
    CheckpointRow,
    EventRow,
    ProjectRow,
    RepositoryRow,
    SessionRow,
    WorkspaceRow,
)
from agentos.pillars.session_manager.interface import CheckpointReason, SessionSpec
from agentos.pillars.session_manager.manager import SessionManager

type SessionFactory = async_sessionmaker[AsyncSession]


@pytest.fixture
async def session_factory(migrated_db_url: str) -> AsyncIterator[SessionFactory]:
    engine = create_engine(migrated_db_url)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()


@pytest.fixture
def bus(session_factory: SessionFactory) -> EventBus:
    return EventBus(session_factory)


# Worker Sessions must reference a real Specialist instance (link revision 0005).
_WORKER_INSTANCES: dict[UUID, UUID] = {}


async def make_project(session_factory: SessionFactory) -> UUID:
    project_id = new_id()
    agent_id = new_id()
    version_id = new_id()
    instance_id = new_id()
    async with session_factory() as session, session.begin():
        session.add(
            ProjectRow(
                id=project_id,
                name="project",
                slug=f"project-{project_id}",
                goal="goal",
                repo_path="/tmp/repo",
                base_branch="main",
                budget_usd=Decimal("10"),
            )
        )
        session.add(
            AgentRow(
                id=agent_id,
                slug=f"agent-{agent_id}",
                display_name="Agent",
                role="worker",
                origin="builtin",
            )
        )
        await session.flush()
        session.add(
            AgentVersionRow(
                id=version_id,
                agent_id=agent_id,
                version="1.0.0",
                instructions="follow the task",
                definition={},
                permissions={},
                content_sha256="0" * 64,
                source="builtin",
            )
        )
        await session.flush()
        session.add(
            AgentInstanceRow(
                id=instance_id,
                project_id=project_id,
                agent_version_id=version_id,
                display_name="Specialist",
                status="working",
            )
        )
    _WORKER_INSTANCES[project_id] = instance_id
    return project_id


async def make_workspace(session_factory: SessionFactory, project_id: UUID) -> UUID:
    repository_id = new_id()
    workspace_id = new_id()
    async with session_factory() as session, session.begin():
        session.add(
            RepositoryRow(
                id=repository_id,
                project_id=project_id,
                path="/tmp/repo",
                base_branch="main",
                base_commit="0" * 40,
                status="prepared",
            )
        )
        await session.flush()
        session.add(
            WorkspaceRow(
                id=workspace_id,
                repository_id=repository_id,
                path=f"/tmp/workspaces/{workspace_id}",
                branch=f"agentos/project/task-{workspace_id}",
                base_commit="0" * 40,
                write_paths=["src"],
                status="active",
            )
        )
    return workspace_id


def make_spec(project_id: UUID, **changes: object) -> SessionSpec:
    values: dict[str, object] = {
        "project_id": project_id,
        "task_id": new_id(),
        "agent_instance_id": _WORKER_INSTANCES[project_id],
        "role": "worker",
        "prompt": "fix it",
        "system_prompt": "follow the task",
        "model": "test-model",
        "max_turns": 3,
        "budget_usd": Decimal("1"),
        "timeout_s": 1,
    }
    values.update(changes)
    return SessionSpec.model_validate(values)


def make_runtime_result(**changes: object) -> RuntimeResult:
    values: dict[str, object] = {
        "status": "completed",
        "final_text": "finished",
        "structured_output": {"ok": True},
        "cost_usd": Decimal("0.25"),
        "turns": 2,
        "input_tokens": 11,
        "output_tokens": 7,
        "cache_read_tokens": 3,
        "cache_write_tokens": 2,
        "runtime_session_ref": "sdk-session-result",
    }
    values.update(changes)
    return RuntimeResult.model_validate(values)


async def insert_session(
    session_factory: SessionFactory,
    project_id: UUID,
    *,
    status: str,
) -> UUID:
    session_id = new_id()
    async with session_factory() as session, session.begin():
        session.add(
            SessionRow(
                id=session_id,
                project_id=project_id,
                task_id=new_id(),
                agent_instance_id=_WORKER_INSTANCES[project_id],
                role="worker",
                status=status,
                model="test-model",
                max_turns=3,
                budget_usd=Decimal("1"),
                spent_usd=Decimal("0"),
                turns=0,
                input_tokens=0,
                output_tokens=0,
                cache_read_tokens=0,
                cache_write_tokens=0,
                provider="fake",
                runtime="fake",
            )
        )
    return session_id


class FakeSnapshotter:
    def __init__(self) -> None:
        self.calls: list[tuple[UUID, str]] = []

    async def snapshot(self, workspace_id: UUID, message: str) -> str | None:
        self.calls.append((workspace_id, message))
        return "a" * 40


async def test_start_and_wait_complete_and_emit_events(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime(
        [
            UsageUpdate(cost_usd=Decimal("0.25"), turns=2, input_tokens=11, output_tokens=7),
            make_runtime_result(),
        ]
    )
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    result = await manager.wait(handle.session_id)

    assert handle.session_id
    assert result.status == "completed"
    assert result.structured_output == {"ok": True}
    assert result.final_text == "finished"
    assert result.cost_usd == Decimal("0.25")
    assert result.turns == 2
    assert result.input_tokens == 11
    assert result.output_tokens == 7
    request = runtime.requests[0]
    assert request.prompt == "fix it"
    assert request.system_prompt == "follow the task"
    assert request.cwd == tmp_path / "sessions" / str(handle.session_id)
    assert request.state_dir == request.cwd / "fake"
    assert request.resume_ref is None
    assert [event.type for event in await bus.replay()] == [
        "session.started",
        "session.completed",
    ]


async def test_runtime_failure_persists_failed_status(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(
        FakeRuntime([Raise(RuntimeError("private error text"))]), session_factory, bus, tmp_path
    )
    handle = await manager.start(make_spec(project_id))
    result = await manager.wait(handle.session_id)

    assert result.status == "failed"
    assert result.failure_reason == "runtime_error:RuntimeError"
    async with session_factory() as session:
        row = await session.get(SessionRow, handle.session_id)
    assert row is not None
    assert row.status == "failed"
    assert row.failure_reason == "runtime_error:RuntimeError"


async def test_max_turns_is_failed_with_reason(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(
        FakeRuntime([make_runtime_result(status="max_turns", error_kind="max_turns")]),
        session_factory,
        bus,
        tmp_path,
    )
    handle = await manager.start(make_spec(project_id))
    result = await manager.wait(handle.session_id)

    assert result.status == "failed"
    assert result.failure_reason == "max_turns"
    async with session_factory() as session:
        row = await session.get(SessionRow, handle.session_id)
    assert row is not None
    assert row.status == "failed"
    assert row.failure_reason == "max_turns"


async def test_budget_exhaustion_persists_distinct_status(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(
        FakeRuntime(
            [make_runtime_result(status="budget_exhausted", cost_usd=Decimal("1.2"), turns=4)]
        ),
        session_factory,
        bus,
        tmp_path,
    )
    handle = await manager.start(make_spec(project_id))
    result = await manager.wait(handle.session_id)

    assert result.status == "budget_exhausted"
    assert result.cost_usd == Decimal("1.2")
    assert result.turns == 4
    events = await bus.replay()
    assert events[-1].type == "session.budget_exhausted"
    assert events[-1].payload["reason"] == "cost_limit_reached"


async def test_timeout_persists_timed_out(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id, timeout_s=0.02))
    result = await manager.wait(handle.session_id)

    assert result.status == "timed_out"
    assert runtime.cancelled
    async with session_factory() as session:
        row = await session.get(SessionRow, handle.session_id)
    assert row is not None
    assert row.status == "timed_out"


async def test_session_view_is_read_only(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await manager.wait(handle.session_id)
    events_before = await bus.replay()

    view = await manager.session_view(handle.session_id)

    assert view.session_id == handle.session_id
    assert view.status == "completed"
    assert view.cost_usd == Decimal("0.25")
    assert view.turns == 2
    assert view.input_tokens == 11
    assert view.output_tokens == 7
    assert view.cache_read_tokens == 3
    assert view.cache_write_tokens == 2
    assert await bus.replay() == events_before


async def test_session_state_and_event_commit_atomically(
    session_factory: SessionFactory,
    bus: EventBus,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)

    async def fail_after_flush(tx: EventTransaction, event: object) -> None:
        await tx.session.flush()
        raise RuntimeError("injected transaction failure")

    monkeypatch.setattr(EventTransaction, "record", fail_after_flush)
    with pytest.raises(RuntimeError, match="injected transaction failure"):
        await manager.start(make_spec(project_id))

    async with session_factory() as session:
        session_count = await session.scalar(select(func.count()).select_from(SessionRow))
        event_count = await session.scalar(select(func.count()).select_from(EventRow))
    assert session_count == 0
    assert event_count == 0


async def test_session_started_completed_events_use_session_identity(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    session_spec = make_spec(project_id)
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)
    handle = await manager.start(session_spec)
    await manager.wait(handle.session_id)
    events = await bus.replay()

    for event in events:
        assert event.project_id == session_spec.project_id
        assert event.task_id == session_spec.task_id
        assert event.agent_instance_id == session_spec.agent_instance_id
        assert event.session_id == handle.session_id
        assert event.actor == "session_manager"
    terminal = events[-1]
    assert set(terminal.payload) == {
        "session_id",
        "role",
        "status",
        "reason",
        "checkpoint_id",
        "cost_usd",
        "turns",
    }
    assert terminal.payload == {
        "session_id": str(handle.session_id),
        "role": "worker",
        "status": "completed",
        "reason": "completed",
        "checkpoint_id": None,
        "cost_usd": "0.25",
        "turns": 2,
    }


async def test_failure_reason_never_contains_secret(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    secret = "sentinel-private-message"
    project_id = await make_project(session_factory)
    manager = SessionManager(
        FakeRuntime([Raise(RuntimeError(secret))]), session_factory, bus, tmp_path
    )
    handle = await manager.start(make_spec(project_id))
    result = await manager.wait(handle.session_id)

    assert result.status == "failed"
    async with session_factory() as session:
        row = await session.get(SessionRow, handle.session_id)
    assert row is not None
    assert secret not in str(row.failure_reason)
    assert secret not in str(row.structured_output)


async def test_checkpoint_persists_progress_and_increments_sequence(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await manager.wait(handle.session_id)
    first_id = await manager.checkpoint(handle.session_id, "progress")
    second_id = await manager.checkpoint(handle.session_id, "manual")

    async with session_factory() as session:
        rows = (
            (
                await session.execute(
                    select(CheckpointRow)
                    .where(CheckpointRow.session_id == handle.session_id)
                    .order_by(CheckpointRow.seq)
                )
            )
            .scalars()
            .all()
        )
    assert [row.seq for row in rows] == [1, 2]
    assert [row.id for row in rows] == [first_id, second_id]
    assert rows[0].reason == "progress"
    assert rows[0].runtime_session_ref == "sdk-session-result"
    assert rows[0].transcript_ref == "transcript.jsonl"
    assert rows[0].progress == {
        "steps_done": [],
        "next_step": "continue",
        "notes": "progress saved",
    }
    assert rows[0].cost_usd == Decimal("0.25")
    assert rows[0].turns == 2


async def test_checkpoint_calls_snapshotter_only_with_workspace(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    snapshotter = FakeSnapshotter()
    manager = SessionManager(
        FakeRuntime([make_runtime_result()]),
        session_factory,
        bus,
        tmp_path,
        snapshotter=snapshotter,
    )
    no_workspace = await manager.start(make_spec(project_id))
    await manager.wait(no_workspace.session_id)
    await manager.checkpoint(no_workspace.session_id, "manual")
    assert snapshotter.calls == []

    workspace_id = await make_workspace(session_factory, project_id)
    with_workspace = await manager.start(make_spec(project_id, workspace_id=workspace_id))
    await manager.wait(with_workspace.session_id)
    checkpoint_id = await manager.checkpoint(with_workspace.session_id, "progress")
    assert snapshotter.calls == [(workspace_id, "checkpoint: progress")]
    async with session_factory() as session:
        checkpoint = await session.get(CheckpointRow, checkpoint_id)
    assert checkpoint is not None
    assert checkpoint.snapshot_commit == "a" * 40


async def test_checkpoint_rejects_unknown_reason_and_missing_session(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await manager.wait(handle.session_id)
    async with session_factory() as session:
        before = await session.scalar(select(func.count()).select_from(CheckpointRow))

    with pytest.raises(AgentOSError):
        await manager.checkpoint(handle.session_id, cast(CheckpointReason, "not-a-reason"))
    with pytest.raises(AgentOSError):
        await manager.checkpoint(new_id(), "manual")
    with pytest.raises(AgentOSError):
        await manager.interrupt(new_id(), "unknown")
    with pytest.raises(AgentOSError):
        await manager.suspend(new_id(), "unknown")
    async with session_factory() as session:
        after = await session.scalar(select(func.count()).select_from(CheckpointRow))
    assert after == before
    await manager.interrupt(handle.session_id, "test_cleanup")


async def test_progress_never_contains_secret(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(
        FakeRuntime([Raise(RuntimeError("checkpoint-secret-sentinel"))]),
        session_factory,
        bus,
        tmp_path,
    )
    handle = await manager.start(make_spec(project_id))
    result = await manager.wait(handle.session_id)
    checkpoint_id = await manager.checkpoint(handle.session_id, "manual")

    assert result.status == "failed"
    async with session_factory() as session:
        checkpoint = await session.get(CheckpointRow, checkpoint_id)
    assert checkpoint is not None
    assert "checkpoint-secret-sentinel" not in str(checkpoint.progress)


async def test_interrupt_and_suspend(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    interrupted = await manager.start(make_spec(project_id))
    wait_interrupted = asyncio.create_task(manager.wait(interrupted.session_id))
    await runtime.hanging.wait()
    await manager.interrupt(interrupted.session_id, "user_interrupt")
    interrupted_result = await wait_interrupted
    assert interrupted_result.status == "interrupted"
    assert runtime.cancelled

    suspended_runtime = FakeRuntime([Hang()])
    suspended_manager = SessionManager(suspended_runtime, session_factory, bus, tmp_path)
    suspended = await suspended_manager.start(make_spec(project_id))
    wait_suspended = asyncio.create_task(suspended_manager.wait(suspended.session_id))
    await suspended_runtime.hanging.wait()
    checkpoint_id = await suspended_manager.suspend(suspended.session_id, "user_suspend")
    suspended_result = await wait_suspended

    assert suspended_result.status == "interrupted"
    assert suspended_result.checkpoint_id == checkpoint_id
    events = await bus.replay()
    terminal = [
        event
        for event in events
        if event.session_id == suspended.session_id and event.type.endswith("interrupted")
    ]
    assert len(terminal) == 1
    assert terminal[0].payload["reason"] == "user_suspend"
    assert terminal[0].payload["checkpoint_id"] == str(checkpoint_id)


async def test_checkpoint_round_trip_and_latest_order(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await manager.wait(handle.session_id)
    first_id = await manager.checkpoint(handle.session_id, "progress")
    second_id = await manager.checkpoint(handle.session_id, "completion")

    async with session_factory() as session:
        first = await session.get(CheckpointRow, first_id)
        second = await session.get(CheckpointRow, second_id)
    assert first is not None
    assert second is not None
    assert first.session_id == second.session_id == handle.session_id
    assert first.seq == 1
    assert second.seq == 2
    assert second.reason == "completion"
    assert second.transcript_ref == "transcript.jsonl"


async def test_latest_checkpoint_query_returns_greatest_seq(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await manager.wait(handle.session_id)
    await manager.checkpoint(handle.session_id, "progress")
    latest_id = await manager.checkpoint(handle.session_id, "manual")

    async with session_factory() as session:
        latest = await session.scalar(
            select(CheckpointRow)
            .where(CheckpointRow.session_id == handle.session_id)
            .order_by(CheckpointRow.seq.desc())
            .limit(1)
        )
    assert latest is not None
    assert latest.id == latest_id
    assert latest.seq == 2


async def test_checkpoint_sequence_unique_per_session(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)
    first = await manager.start(make_spec(project_id))
    second = await manager.start(make_spec(project_id))
    await manager.wait(first.session_id)
    await manager.wait(second.session_id)
    first_checkpoint = await manager.checkpoint(first.session_id, "manual")

    with pytest.raises(IntegrityError):
        async with session_factory() as session, session.begin():
            session.add(
                CheckpointRow(
                    id=new_id(),
                    session_id=first.session_id,
                    seq=1,
                    reason="manual",
                    transcript_ref="transcript.jsonl",
                    progress={"steps_done": [], "next_step": "continue", "notes": "saved"},
                    cost_usd=Decimal("0"),
                    turns=0,
                )
            )
            await session.flush()

    second_checkpoint = await manager.checkpoint(second.session_id, "manual")
    async with session_factory() as session:
        second_row = await session.get(CheckpointRow, second_checkpoint)
    assert second_row is not None
    assert second_row.seq == 1
    assert first_checkpoint != second_checkpoint


async def test_recover_interrupted_marks_stale_host_sessions(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    stale_starting = await insert_session(session_factory, project_id, status="starting")
    stale_active = await insert_session(session_factory, project_id, status="active")
    completed = await insert_session(session_factory, project_id, status="completed")
    manager = SessionManager(FakeRuntime([Hang()]), session_factory, bus, tmp_path)

    outcomes = await manager.recover_interrupted()

    assert {outcome.session_id for outcome in outcomes} == {stale_starting, stale_active}
    async with session_factory() as session:
        starting_row = await session.get(SessionRow, stale_starting)
        active_row = await session.get(SessionRow, stale_active)
        completed_row = await session.get(SessionRow, completed)
        events = (
            (
                await session.execute(
                    select(EventRow).where(
                        EventRow.session_id.in_([stale_starting, stale_active, completed])
                    )
                )
            )
            .scalars()
            .all()
        )
    assert starting_row is not None and starting_row.status == "interrupted"
    assert active_row is not None and active_row.status == "interrupted"
    assert completed_row is not None and completed_row.status == "completed"
    assert len(events) == 2
    assert {event.session_id for event in events} == {stale_starting, stale_active}


async def test_recover_interrupted_skips_sessions_this_manager_is_running(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await runtime.hanging.wait()

    outcomes = await manager.recover_interrupted()

    assert outcomes == []
    async with session_factory() as session:
        row = await session.get(SessionRow, handle.session_id)
        interrupted_count = await session.scalar(
            select(func.count())
            .select_from(EventRow)
            .where(
                EventRow.session_id == handle.session_id,
                EventRow.type == "session.interrupted",
            )
        )
    assert row is not None
    assert row.status in {"starting", "active"}
    assert interrupted_count == 0

    await manager.interrupt(handle.session_id, "test_cleanup")
    async with session_factory() as session:
        interrupted_count = await session.scalar(
            select(func.count())
            .select_from(EventRow)
            .where(
                EventRow.session_id == handle.session_id,
                EventRow.type == "session.interrupted",
            )
        )
    assert interrupted_count == 1


async def test_second_wait_returns_same_result_without_rerun(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([make_runtime_result()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))

    first = await manager.wait(handle.session_id)
    second = await manager.wait(handle.session_id)

    assert first == second
    assert len(runtime.requests) == 1


async def test_wait_on_unknown_session_raises(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    manager = SessionManager(FakeRuntime([make_runtime_result()]), session_factory, bus, tmp_path)

    with pytest.raises(AgentOSError):
        await manager.wait(new_id())


async def test_interrupt_records_exactly_one_terminal_event(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    waiting = asyncio.create_task(manager.wait(handle.session_id))
    await runtime.hanging.wait()
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert not runtime.cancelled

    await manager.interrupt(handle.session_id, "user_interrupt")
    result = await manager.wait(handle.session_id)

    assert result.status == "interrupted"
    async with session_factory() as session:
        events = (
            (
                await session.execute(
                    select(EventRow).where(
                        EventRow.session_id == handle.session_id,
                        EventRow.type == "session.interrupted",
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(events) == 1
    assert events[0].payload["reason"] == "user_interrupt"


async def test_second_interrupt_records_nothing(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    waiting = asyncio.create_task(manager.wait(handle.session_id))
    await runtime.hanging.wait()
    await manager.interrupt(handle.session_id, "first_interrupt")
    await waiting

    async with session_factory() as session:
        before = await session.scalar(
            select(func.count())
            .select_from(EventRow)
            .where(EventRow.session_id == handle.session_id)
        )
    await manager.interrupt(handle.session_id, "second_interrupt")
    async with session_factory() as session:
        after = await session.scalar(
            select(func.count())
            .select_from(EventRow)
            .where(EventRow.session_id == handle.session_id)
        )
    assert after == before

    completed_session_id = await insert_session(session_factory, project_id, status="completed")
    await manager.interrupt(completed_session_id, "late_interrupt")
    async with session_factory() as session:
        completed_events = await session.scalar(
            select(func.count())
            .select_from(EventRow)
            .where(EventRow.session_id == completed_session_id)
        )
    assert completed_events == 0


async def test_runtime_session_ref_from_result_is_stored(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(
        FakeRuntime([make_runtime_result(runtime_session_ref="sdk-new-session-id")]),
        session_factory,
        bus,
        tmp_path,
    )
    handle = await manager.start(make_spec(project_id))
    await manager.wait(handle.session_id)

    async with session_factory() as session:
        row = await session.get(SessionRow, handle.session_id)
    assert row is not None
    assert row.runtime_session_ref == "sdk-new-session-id"


async def test_session_becomes_active_while_its_run_is_in_progress(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await runtime.hanging.wait()

    view = await manager.session_view(handle.session_id)

    assert view.status == "active"
    await manager.interrupt(handle.session_id, "test_cleanup")
    assert (await manager.wait(handle.session_id)).status == "interrupted"


async def test_started_and_checkpointed_events_carry_session_id_and_role(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await runtime.hanging.wait()
    checkpoint_id = await manager.checkpoint(handle.session_id, "progress")
    await manager.interrupt(handle.session_id, "test_cleanup")

    events = {event.type: event for event in await bus.replay()}

    assert events["session.started"].payload == {
        "session_id": str(handle.session_id),
        "role": "worker",
    }
    assert events["session.checkpointed"].payload == {
        "session_id": str(handle.session_id),
        "role": "worker",
        "checkpoint_id": str(checkpoint_id),
        "reason": "progress",
    }


async def test_a_session_records_the_provider_and_runtime_that_ran_it(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime(
        [make_runtime_result(runtime_session_ref="claude-session-7")],
        provider_id="anthropic",
        runtime_id="claude-agent-sdk",
    )
    manager = SessionManager(runtime, session_factory, bus, tmp_path)

    handle = await manager.start(make_spec(project_id))
    result = await manager.wait(handle.session_id)
    view = await manager.session_view(handle.session_id)

    request = runtime.requests[0]
    assert (request.provider, request.runtime) == ("anthropic", "claude-agent-sdk")
    assert request.state_dir == tmp_path / "sessions" / str(handle.session_id) / "claude-agent-sdk"
    assert (result.provider, result.runtime) == ("anthropic", "claude-agent-sdk")
    assert result.runtime_session_ref == "claude-session-7"
    assert (view.provider, view.runtime) == ("anthropic", "claude-agent-sdk")
    assert view.runtime_session_ref == "claude-session-7"


async def test_an_interrupted_session_still_names_its_provider_and_runtime(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()], provider_id="anthropic", runtime_id="claude-agent-sdk")
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(make_spec(project_id))
    await runtime.hanging.wait()

    await manager.interrupt(handle.session_id, "user_requested")
    result = await manager.wait(handle.session_id)
    view = await manager.session_view(handle.session_id)

    assert result.status == "interrupted"
    assert (result.provider, result.runtime) == ("anthropic", "claude-agent-sdk")
    assert (view.provider, view.runtime) == ("anthropic", "claude-agent-sdk")
    assert view.runtime_session_ref is None


def make_capabilities(**changes: object) -> RuntimeCapabilities:
    values: dict[str, object] = {
        "providers": frozenset({"fake"}),
        "structured_output": True,
        "built_in_tools": True,
        "mcp": True,
        "per_tool_permissions": True,
        "hard_budget": True,
        "resume": True,
        "environments": frozenset({"host"}),
    }
    values.update(changes)
    return RuntimeCapabilities.model_validate(values)


class NeverStartedRuntime:
    """Fails the test if the Session Manager ever calls run()."""

    def __init__(
        self,
        capabilities: RuntimeCapabilities,
        *,
        provider_id: str = "fake",
        runtime_id: str = "fake",
    ) -> None:
        self.provider_id = provider_id
        self.runtime_id = runtime_id
        self.capabilities = capabilities
        self.started = False

    async def run(self, request: RuntimeRequest) -> AsyncIterator[RuntimeEvent]:
        self.started = True
        raise AssertionError("runtime started for a Session it cannot run")
        yield  # pragma: no cover


async def test_supported_required_features_start_and_run(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([make_runtime_result()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    spec = make_spec(
        project_id,
        output_schema={"type": "object"},
        required_features=frozenset({"structured_output", "built_in_tools"}),
    )

    handle = await manager.start(spec)
    result = await manager.wait(handle.session_id)

    assert result.status == "completed"
    assert len(runtime.requests) == 1
    assert [event.type for event in await bus.replay()] == [
        "session.started",
        "session.completed",
    ]


async def test_unsupported_required_feature_refuses_session_before_runtime_call(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = NeverStartedRuntime(make_capabilities(resume=False))
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    spec = make_spec(project_id, required_features=frozenset({"resume"}))

    handle = await manager.start(spec)
    result = await manager.wait(handle.session_id)

    assert not runtime.started
    assert result.status == "failed"
    assert result.failure_reason == "unsupported_runtime_capability:resume"
    assert (result.provider, result.runtime) == ("fake", "fake")
    async with session_factory() as session:
        row = await session.get(SessionRow, handle.session_id)
    assert row is not None
    assert row.status == "failed"
    assert row.failure_reason == "unsupported_runtime_capability:resume"
    assert row.spent_usd == Decimal(0)
    events = await bus.replay()
    assert [event.type for event in events] == ["session.failed"]
    assert events[0].session_id == handle.session_id
    assert events[0].payload == {
        "session_id": str(handle.session_id),
        "role": "worker",
        "status": "failed",
        "reason": "unsupported_runtime_capability:resume",
        "checkpoint_id": None,
        "cost_usd": "0",
        "turns": 0,
    }


async def test_fake_runtime_without_required_feature_is_refused_before_its_script_runs(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime(
        [make_runtime_result()],
        capabilities=make_capabilities(resume=False),
    )
    manager = SessionManager(runtime, session_factory, bus, tmp_path)

    handle = await manager.start(make_spec(project_id, required_features=frozenset({"resume"})))
    result = await manager.wait(handle.session_id)

    assert runtime.requests == []
    assert result.status == "failed"
    assert result.failure_reason == "unsupported_runtime_capability:resume"


async def test_output_schema_requires_structured_output_capability(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = NeverStartedRuntime(make_capabilities(structured_output=False))
    manager = SessionManager(runtime, session_factory, bus, tmp_path)

    handle = await manager.start(make_spec(project_id, output_schema={"type": "object"}))
    result = await manager.wait(handle.session_id)

    assert not runtime.started
    assert result.status == "failed"
    assert result.failure_reason == "unsupported_runtime_capability:structured_output"


async def test_every_session_requires_hard_budget_and_host_support(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    no_budget = NeverStartedRuntime(make_capabilities(hard_budget=False))
    budget_manager = SessionManager(no_budget, session_factory, bus, tmp_path)

    budget_handle = await budget_manager.start(make_spec(project_id))
    budget_result = await budget_manager.wait(budget_handle.session_id)

    assert not no_budget.started
    assert budget_result.status == "failed"
    assert budget_result.failure_reason == "unsupported_runtime_capability:hard_budget"

    container_only = NeverStartedRuntime(make_capabilities(environments=frozenset({"container"})))
    host_manager = SessionManager(container_only, session_factory, bus, tmp_path)

    host_handle = await host_manager.start(make_spec(project_id))
    host_result = await host_manager.wait(host_handle.session_id)

    assert not container_only.started
    assert host_result.status == "failed"
    assert host_result.failure_reason == "unsupported_runtime_capability:host"


async def test_refusal_records_multiple_missing_features_in_a_stable_order(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = NeverStartedRuntime(make_capabilities(resume=False, mcp=False))
    manager = SessionManager(runtime, session_factory, bus, tmp_path)

    handle = await manager.start(
        make_spec(project_id, required_features=frozenset({"resume", "mcp"}))
    )
    result = await manager.wait(handle.session_id)

    assert result.status == "failed"
    assert result.failure_reason == "unsupported_runtime_capability:mcp,resume"
    events = await bus.replay()
    assert [event.type for event in events] == ["session.failed"]
    assert events[0].payload["reason"] == "unsupported_runtime_capability:mcp,resume"


async def test_refusal_sorts_missing_features_and_host_together(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = NeverStartedRuntime(
        make_capabilities(
            resume=False,
            structured_output=False,
            environments=frozenset({"container"}),
        )
    )
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    spec = make_spec(
        project_id,
        output_schema={"type": "object"},
        required_features=frozenset({"resume"}),
    )

    handle = await manager.start(spec)
    result = await manager.wait(handle.session_id)

    assert not runtime.started
    assert result.status == "failed"
    assert result.failure_reason == ("unsupported_runtime_capability:host,resume,structured_output")
    events = await bus.replay()
    assert [event.type for event in events] == ["session.failed"]
    assert events[0].payload["reason"] == (
        "unsupported_runtime_capability:host,resume,structured_output"
    )


async def test_runtime_provider_must_be_declared_in_its_capabilities(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = NeverStartedRuntime(
        make_capabilities(providers=frozenset({"anthropic"})),
        provider_id="openai",
        runtime_id="codex-app-server",
    )
    manager = SessionManager(runtime, session_factory, bus, tmp_path)

    handle = await manager.start(make_spec(project_id))
    result = await manager.wait(handle.session_id)

    assert not runtime.started
    assert result.status == "failed"
    assert result.failure_reason == "unsupported_runtime_capability:provider:openai"
    assert (result.provider, result.runtime) == ("openai", "codex-app-server")
    events = await bus.replay()
    assert [event.type for event in events] == ["session.failed"]
    assert events[0].payload["reason"] == "unsupported_runtime_capability:provider:openai"
