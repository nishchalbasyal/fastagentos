import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.core.ids import new_id
from agentos.infrastructure.events import EventBus
from agentos.infrastructure.runtime import (
    FakeRuntime,
    Hang,
    Raise,
    RuntimeResult,
    TextDelta,
    UsageUpdate,
)
from agentos.infrastructure.storage.postgres.engine import create_engine, create_session_factory
from agentos.infrastructure.storage.postgres.models import (
    CheckpointRow,
    ProjectRow,
    SessionRow,
)
from agentos.pillars.session_manager.interface import SessionSpec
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


async def make_project(session_factory: SessionFactory) -> UUID:
    project_id = new_id()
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
    return project_id


def spec(project_id: UUID, **changes: object) -> SessionSpec:
    values: dict[str, object] = {
        "project_id": project_id,
        "task_id": new_id(),
        "agent_instance_id": new_id(),
        "role": "worker",
        "prompt": "fix it",
        "model": "test-model",
        "max_turns": 3,
        "budget_usd": Decimal("1"),
        "timeout_s": 1,
    }
    values.update(changes)
    return SessionSpec.model_validate(values)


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
            TextDelta(text="done"),
            UsageUpdate(cost_usd=Decimal("0.25"), turns=2),
            RuntimeResult(
                status="completed",
                final_text="done",
                structured_output={"ok": True},
                cost_usd=Decimal("0.25"),
                turns=2,
                sdk_session_id="sdk-1",
            ),
        ]
    )
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    handle = await manager.start(spec(project_id))
    result = await manager.wait(handle.session_id)
    assert result.status == "completed"
    assert result.structured_output == {"ok": True}
    replayed = await bus.replay()
    types = [event.type for event in replayed]
    assert types == ["session.started", "session.completed"]


async def test_session_started_completed_events_use_session_identity(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime(
        [
            RuntimeResult(
                status="completed",
                cost_usd=Decimal("0.1"),
                turns=1,
            )
        ]
    )
    manager = SessionManager(runtime, session_factory, bus, tmp_path)
    session_spec = spec(project_id)
    handle = await manager.start(session_spec)
    await manager.wait(handle.session_id)
    events = await bus.replay()
    for event in events:
        assert event.project_id == project_id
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


async def test_runtime_failure_persists_failed_status(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(
        FakeRuntime([Raise(RuntimeError("secret sentinel"))]),
        session_factory,
        bus,
        tmp_path,
    )
    handle = await manager.start(spec(project_id))
    result = await manager.wait(handle.session_id)
    assert result.status == "failed"
    assert result.failure_reason == "runtime_error:RuntimeError"
    async with session_factory() as session:
        row = await session.get(SessionRow, handle.session_id)
        assert row is not None
        assert row.status == "failed"
        assert "sentinel" not in (row.failure_reason or "")


async def test_budget_exhaustion_and_timeout(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    budget_manager = SessionManager(
        FakeRuntime(
            [
                RuntimeResult(
                    status="budget_exhausted",
                    cost_usd=Decimal("1.25"),
                    turns=4,
                )
            ]
        ),
        session_factory,
        bus,
        tmp_path,
    )
    budget_handle = await budget_manager.start(spec(project_id))
    budget_result = await budget_manager.wait(budget_handle.session_id)
    assert budget_result.status == "budget_exhausted"

    timeout_manager = SessionManager(
        FakeRuntime([Hang()]),
        session_factory,
        bus,
        tmp_path,
    )
    timeout_handle = await timeout_manager.start(spec(project_id, timeout_s=0.01))
    timeout_result = await timeout_manager.wait(timeout_handle.session_id)
    assert timeout_result.status == "timed_out"


async def test_checkpoint_round_trip_and_latest_order(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    manager = SessionManager(
        FakeRuntime([RuntimeResult(status="completed", cost_usd=Decimal("0.2"), turns=1)]),
        session_factory,
        bus,
        tmp_path,
    )
    handle = await manager.start(spec(project_id))
    first = await manager.checkpoint(handle.session_id, "progress")
    second = await manager.checkpoint(handle.session_id, "manual")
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
    assert second != first


async def test_checkpoint_calls_snapshotter_only_with_workspace(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    snapshotter = FakeSnapshotter()
    manager = SessionManager(
        FakeRuntime([RuntimeResult(status="completed", cost_usd=Decimal("0.2"), turns=1)]),
        session_factory,
        bus,
        tmp_path,
        snapshotter=snapshotter,
    )
    without_workspace = await manager.start(spec(project_id))
    await manager.checkpoint(without_workspace.session_id, "manual")
    assert snapshotter.calls == []

    workspace_id = new_id()
    with_workspace = await manager.start(spec(project_id, workspace_id=workspace_id))
    await manager.checkpoint(with_workspace.session_id, "progress")
    assert snapshotter.calls == [(workspace_id, "checkpoint: progress")]


async def test_suspend_interrupt_and_recover(
    session_factory: SessionFactory, bus: EventBus, tmp_path: Path
) -> None:
    project_id = await make_project(session_factory)
    runtime = FakeRuntime([Hang()])
    manager = SessionManager(runtime, session_factory, bus, tmp_path)

    active = await manager.start(spec(project_id))
    wait_task = asyncio.create_task(manager.wait(active.session_id))
    await runtime.hanging.wait()
    await manager.interrupt(active.session_id, "user_interrupt")
    await wait_task

    suspended = await manager.start(spec(project_id))
    await manager.suspend(suspended.session_id, "suspend")

    starting = await manager.start(spec(project_id))
    recovered = await manager.recover_interrupted()
    assert starting.session_id in {item.session_id for item in recovered}
