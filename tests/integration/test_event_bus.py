import asyncio
from collections.abc import AsyncIterator
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.core.errors import AgentOSError
from agentos.core.ids import new_id
from agentos.infrastructure.events import (
    Event,
    EventBus,
    StoredEvent,
    Subscription,
    SubscriptionLagged,
)
from agentos.infrastructure.storage.postgres.engine import create_engine, create_session_factory
from agentos.infrastructure.storage.postgres.models import EventRow, ProjectRow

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


class _Boom(Exception):
    pass


async def _make_project(session_factory: SessionFactory, slug: str) -> UUID:
    project_id = new_id()
    async with session_factory() as session, session.begin():
        session.add(
            ProjectRow(
                id=project_id,
                name=slug,
                slug=slug,
                goal="goal",
                repo_path="/tmp/repo",
                base_branch="main",
                budget_usd=Decimal("1"),
            )
        )
    return project_id


def _event(
    event_type: str = "session.started",
    *,
    project_id: UUID | None = None,
    payload: dict[str, object] | None = None,
) -> Event:
    return Event.model_validate(
        {
            "type": event_type,
            "actor": "master",
            "project_id": project_id,
            "payload": payload or {},
        }
    )


async def _record(bus: EventBus, event: Event) -> StoredEvent:
    async with bus.transaction() as tx:
        return await tx.record(event)


async def test_round_trip_and_redaction(bus: EventBus, session_factory: SessionFactory) -> None:
    stored = await _record(
        bus,
        _event(
            payload={
                "api_key": "hunter2",
                "path": "a.ts",
                "auth": {"accessToken": "t-123", "input_tokens": 42},
                "note": "the key sk-ant-abc123 leaked",
                "remote": "cloned https://alice:pw@example.com/r.git ok",
            }
        ),
    )
    expected = {
        "api_key": "[REDACTED]",
        "path": "a.ts",
        "auth": {"accessToken": "[REDACTED]", "input_tokens": 42},
        "note": "[REDACTED]",
        "remote": "cloned https://[REDACTED]@example.com/r.git ok",
    }
    assert isinstance(stored.created_at, datetime)
    assert stored.payload == expected

    assert await bus.replay() == [stored]
    async with session_factory() as session:
        row = (await session.execute(select(EventRow))).scalar_one()
    assert row.id == stored.id
    assert row.payload == expected


async def test_delivered_only_after_commit(bus: EventBus) -> None:
    sub = bus.subscribe()
    async with bus.transaction() as tx:
        stored = await tx.record(_event())
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(anext(sub), timeout=0.1)
    assert await asyncio.wait_for(anext(sub), timeout=2) == stored
    sub.close()


async def test_rollback_delivers_and_persists_nothing(bus: EventBus) -> None:
    sub = bus.subscribe()
    with pytest.raises(_Boom):
        async with bus.transaction() as tx:
            await tx.record(_event())
            raise _Boom
    assert await bus.replay() == []
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(anext(sub), timeout=0.1)
    sub.close()


async def test_state_change_and_event_share_a_transaction(
    bus: EventBus, session_factory: SessionFactory
) -> None:
    project_id = new_id()
    with pytest.raises(_Boom):
        async with bus.transaction() as tx:
            tx.session.add(
                ProjectRow(
                    id=project_id,
                    name="p",
                    slug="p",
                    goal="g",
                    repo_path="/tmp/repo",
                    base_branch="main",
                    budget_usd=Decimal("1"),
                )
            )
            await tx.session.flush()
            await tx.record(_event(project_id=project_id))
            raise _Boom
    async with session_factory() as session:
        projects = await session.scalar(select(func.count()).select_from(ProjectRow))
        events = await session.scalar(select(func.count()).select_from(EventRow))
    assert (projects, events) == (0, 0)


async def test_filters_by_type_and_project(bus: EventBus, session_factory: SessionFactory) -> None:
    p1 = await _make_project(session_factory, "p1")
    p2 = await _make_project(session_factory, "p2")
    by_type = bus.subscribe(types=["task.done"])
    by_project = bus.subscribe(project_id=p1)
    both = bus.subscribe(types=["task.done"], project_id=p1)

    async with bus.transaction() as tx:
        e1 = await tx.record(_event("session.started", project_id=p1))
        e2 = await tx.record(_event("task.done", project_id=p1))
        e3 = await tx.record(_event("task.done", project_id=p2))
        e4 = await tx.record(_event("session.started", project_id=None))

    async def drain(count: int, sub: Subscription) -> list[StoredEvent]:
        return [await asyncio.wait_for(anext(sub), timeout=2) for _ in range(count)]

    assert await drain(2, by_type) == [e2, e3]
    assert await drain(2, by_project) == [e1, e2]
    assert await drain(1, both) == [e2]
    for sub in (by_type, by_project, both):
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(anext(sub), timeout=0.1)
        sub.close()
    assert e4.project_id is None


async def test_lagging_subscriber_gets_subscription_lagged(bus: EventBus) -> None:
    lagging = bus.subscribe(max_pending=2)
    healthy = bus.subscribe()
    async with bus.transaction() as tx:
        stored = [await tx.record(_event()) for _ in range(3)]

    assert [await asyncio.wait_for(anext(healthy), timeout=2) for _ in range(3)] == stored
    with pytest.raises(SubscriptionLagged):
        await asyncio.wait_for(anext(lagging), timeout=2)
    with pytest.raises(SubscriptionLagged):
        await asyncio.wait_for(anext(lagging), timeout=2)
    assert len(await bus.replay()) == 3

    later = await _record(bus, _event())
    assert await asyncio.wait_for(anext(healthy), timeout=2) == later
    lagging.close()
    with pytest.raises(StopAsyncIteration):
        await anext(lagging)
    healthy.close()


async def test_close_wakes_a_waiting_consumer(bus: EventBus) -> None:
    sub = bus.subscribe()
    waiter = asyncio.create_task(anext(sub))
    await asyncio.sleep(0)
    assert not waiter.done()
    sub.close()
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(waiter, timeout=2)


async def test_argument_validation(bus: EventBus) -> None:
    with pytest.raises(ValueError):
        bus.subscribe(max_pending=0)
    with pytest.raises(ValueError):
        await bus.replay(limit=0)
    with pytest.raises(ValueError):
        await bus.replay(limit=10_001)
    with pytest.raises(ValueError):
        bus.subscribe(types="task.done")  # a bare str would be split into characters


async def test_ids_follow_commit_order(bus: EventBus) -> None:
    a_recorded = asyncio.Event()
    b_started = asyncio.Event()
    release_a = asyncio.Event()

    async def tx_a() -> None:
        async with bus.transaction() as tx:
            await tx.record(_event("task.a"))
            a_recorded.set()
            await release_a.wait()

    async def tx_b() -> None:
        async with bus.transaction() as tx:
            b_started.set()
            await tx.record(_event("task.b"))

    task_a = asyncio.create_task(tx_a())
    await a_recorded.wait()
    task_b = asyncio.create_task(tx_b())
    await b_started.wait()
    done, _ = await asyncio.wait({task_b}, timeout=0.3)
    assert not done, "B's record must block on the advisory lock while A is open"

    release_a.set()
    await asyncio.wait_for(asyncio.gather(task_a, task_b), timeout=5)
    events = await bus.replay(after_id=0)
    assert [e.type for e in events] == ["task.a", "task.b"]
    assert events[0].id < events[1].id


async def test_replay_resumes_after_cursor(bus: EventBus) -> None:
    stored = [await _record(bus, _event(payload={"n": n})) for n in range(5)]
    assert await bus.replay(after_id=stored[1].id) == stored[2:]
    assert await bus.replay(limit=2) == stored[:2]


async def _assert_nothing_delivered_or_stored(bus: EventBus, sub: Subscription) -> None:
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(anext(sub), timeout=0.1)
    sub.close()


async def test_rollback_inside_block_then_clean_exit_raises_and_delivers_nothing(
    bus: EventBus,
) -> None:
    sub = bus.subscribe()
    with pytest.raises(AgentOSError, match="ended"):
        async with bus.transaction() as tx:
            await tx.record(_event())
            await tx.session.rollback()
    assert await bus.replay() == []
    await _assert_nothing_delivered_or_stored(bus, sub)


async def test_commit_inside_block_then_record_raises(bus: EventBus) -> None:
    sub = bus.subscribe()
    with pytest.raises(AgentOSError, match="ended"):
        async with bus.transaction() as tx:
            await tx.record(_event("task.a"))
            await tx.session.commit()
            await tx.record(_event("task.b"))
    await _assert_nothing_delivered_or_stored(bus, sub)


async def test_commit_inside_block_then_clean_exit_raises_and_delivers_nothing(
    bus: EventBus,
) -> None:
    sub = bus.subscribe()
    with pytest.raises(AgentOSError, match="ended"):
        async with bus.transaction() as tx:
            await tx.record(_event())
            await tx.session.commit()
    await _assert_nothing_delivered_or_stored(bus, sub)


async def test_failing_rollback_does_not_mask_the_original_exception(
    bus: EventBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _broken_rollback(self: AsyncSession) -> None:
        raise RuntimeError("rollback failed")

    with pytest.raises(_Boom):
        async with bus.transaction() as tx:
            await tx.record(_event())
            monkeypatch.setattr(AsyncSession, "rollback", _broken_rollback)
            raise _Boom
