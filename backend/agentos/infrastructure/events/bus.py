"""In-process event bus: persists in the caller's transaction, delivers after commit."""

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Callable, Collection
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from typing import Final, Self
from uuid import UUID

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, AsyncSessionTransaction, async_sessionmaker

from agentos.core.errors import AgentOSError
from agentos.infrastructure.events.model import Event, StoredEvent
from agentos.infrastructure.events.redaction import redact
from agentos.infrastructure.storage.postgres.models import EventRow

EVENTS_APPEND_LOCK_KEY: Final = 0x4147454E54455631  # ASCII "AGENTEV1"

_MAX_REPLAY_LIMIT: Final = 10_000


class SubscriptionLagged(AgentOSError):
    """The subscriber fell behind; resume with replay(after_id=<last seen id>)."""


class Subscription:
    """Async iterator of committed events with a bounded buffer.

    Delivery never blocks the publisher. If the buffer would overflow, the
    subscription is detached and the next ``__anext__`` raises SubscriptionLagged.
    """

    def __init__(
        self,
        *,
        types: frozenset[str] | None,
        project_id: UUID | None,
        max_pending: int,
        on_detach: Callable[["Subscription"], None],
    ) -> None:
        self._types = types
        self._project_id = project_id
        self._max_pending = max_pending
        self._buffer: deque[StoredEvent] = deque()
        self._wakeup = asyncio.Event()
        self._closed = False
        self._lagged = False
        self._on_detach = on_detach

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> StoredEvent:
        while True:
            if self._closed:
                raise StopAsyncIteration
            if self._lagged:
                raise SubscriptionLagged("subscriber lagged; replay from the last seen id")
            if self._buffer:
                return self._buffer.popleft()
            self._wakeup.clear()
            await self._wakeup.wait()

    def close(self) -> None:
        """Stop receiving events; pending and future ``__anext__`` raise StopAsyncIteration."""
        self._closed = True
        self._buffer.clear()
        self._wakeup.set()
        self._on_detach(self)

    def _matches(self, event: StoredEvent) -> bool:
        if self._types is not None and event.type not in self._types:
            return False
        return self._project_id is None or event.project_id == self._project_id

    def _deliver(self, event: StoredEvent) -> None:
        if self._closed or self._lagged or not self._matches(event):
            return
        if len(self._buffer) >= self._max_pending:
            self._lagged = True
            self._buffer.clear()
            self._wakeup.set()
            self._on_detach(self)
            return
        self._buffer.append(event)
        self._wakeup.set()


class EventTransaction:
    """Handle for recording events inside the bus-owned transaction.

    The bus owns the transaction. Do not commit or roll back ``session`` yourself
    and never record inside ``begin_nested()``: ending the transaction releases
    the lock that orders event ids, so the bus raises AgentOSError and delivers
    nothing.
    """

    def __init__(self, session: AsyncSession, transaction: AsyncSessionTransaction) -> None:
        self.session = session
        self._transaction = transaction
        self._recorded: list[StoredEvent] = []

    def _ensure_active(self) -> None:
        if not self._transaction.is_active:
            raise AgentOSError(
                "The event transaction was ended by the caller (commit or rollback on "
                "tx.session); let the bus commit and roll back."
            )

    async def record(self, event: Event) -> StoredEvent:
        """Persist an event in this transaction and return it as stored.

        Record events as the last step before commit; the lock serialises
        event-writing transactions so ids are assigned in commit order.
        """
        self._ensure_active()
        # Idempotent within one transaction; the lock lasts until the transaction ends.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": EVENTS_APPEND_LOCK_KEY}
        )
        payload = redact(event.payload)
        result = await self.session.execute(
            insert(EventRow)
            .values(
                type=event.type,
                project_id=event.project_id,
                task_id=event.task_id,
                agent_instance_id=event.agent_instance_id,
                session_id=event.session_id,
                actor=event.actor,
                payload=payload,
            )
            .returning(EventRow.id, EventRow.created_at)
        )
        row = result.one()
        stored = StoredEvent(
            **event.model_dump(exclude={"payload"}),
            payload=payload,
            id=row.id,
            created_at=row.created_at,
        )
        self._recorded.append(stored)
        return stored


class EventBus:
    """Persists events through the caller's transaction and fans them out after commit."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._subscriptions: set[Subscription] = set()

    def transaction(self) -> AbstractAsyncContextManager[EventTransaction]:
        """Open a transaction; commit then deliver on clean exit, roll back on error.

        Do not commit or roll back ``tx.session`` inside the block, and never record
        inside ``begin_nested()``; either raises AgentOSError and delivers nothing.
        """
        return self._transaction()

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[EventTransaction]:
        async with self._session_factory() as session:
            transaction = await session.begin()
            tx = EventTransaction(session, transaction)
            try:
                yield tx
                tx._ensure_active()
                await session.commit()
            except BaseException:
                with suppress(Exception):  # never mask the exception already propagating
                    await session.rollback()
                raise
        for event in tx._recorded:
            for subscription in tuple(self._subscriptions):
                subscription._deliver(event)

    def subscribe(
        self,
        *,
        types: Collection[str] | None = None,
        project_id: UUID | None = None,
        max_pending: int = 1000,
    ) -> Subscription:
        """Subscribe to events committed from now on."""
        if isinstance(types, str):
            raise ValueError("types must be a collection of strings, not a single str")
        if max_pending < 1:
            raise ValueError("max_pending must be at least 1")
        subscription = Subscription(
            types=None if types is None else frozenset(types),
            project_id=project_id,
            max_pending=max_pending,
            on_detach=self._subscriptions.discard,
        )
        self._subscriptions.add(subscription)
        return subscription

    async def replay(
        self, *, after_id: int = 0, project_id: UUID | None = None, limit: int = 500
    ) -> list[StoredEvent]:
        """Return stored events with id > after_id, ordered by id."""
        if not 1 <= limit <= _MAX_REPLAY_LIMIT:
            raise ValueError(f"limit must be between 1 and {_MAX_REPLAY_LIMIT}")
        query = select(EventRow).where(EventRow.id > after_id).order_by(EventRow.id).limit(limit)
        if project_id is not None:
            query = query.where(EventRow.project_id == project_id)
        async with self._session_factory() as session:
            rows = (await session.execute(query)).scalars().all()
        return [
            StoredEvent.model_validate(
                {
                    "id": row.id,
                    "type": row.type,
                    "actor": row.actor,
                    "project_id": row.project_id,
                    "task_id": row.task_id,
                    "agent_instance_id": row.agent_instance_id,
                    "session_id": row.session_id,
                    "payload": row.payload,
                    "created_at": row.created_at,
                }
            )
            for row in rows
        ]
