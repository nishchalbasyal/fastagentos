"""Persistence port for Projects and their discovery questions.

Every method takes the caller's database session (the event bus transaction's), so a status
change, the rows it touches and its event commit together (ADR 0004). `None` opens a session
of the store's own, for reads.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from agentos.pillars.master_agent.interface import DiscoveryAnswer, ProjectStatus, ProjectView


@dataclass(frozen=True)
class ProjectRecord:
    """A new Project as it is written, in status `draft`."""

    project_id: uuid.UUID
    name: str
    slug: str
    goal: str
    repo_path: str
    base_branch: str
    budget_usd: Decimal


@dataclass(frozen=True)
class NewQuestion:
    question_id: uuid.UUID
    ordinal: int
    question: str
    rationale: str | None


class ProjectStore(Protocol):
    async def create(self, record: ProjectRecord, session: AsyncSession | None = None) -> None: ...

    async def status(
        self,
        project_id: uuid.UUID,
        session: AsyncSession | None = None,
        *,
        for_update: bool = False,
    ) -> ProjectStatus | None:
        """The Project's status, or None if it does not exist; `for_update` locks the row."""
        ...

    async def set_status(
        self, project_id: uuid.UUID, status: ProjectStatus, session: AsyncSession | None = None
    ) -> None: ...

    async def add_questions(
        self,
        project_id: uuid.UUID,
        questions: Sequence[NewQuestion],
        session: AsyncSession | None = None,
    ) -> None: ...

    async def record_answer(
        self, project_id: uuid.UUID, answer: DiscoveryAnswer, session: AsyncSession | None = None
    ) -> bool:
        """Store an answer or a skip, replacing an earlier one; False if no such question."""
        ...

    async def view(
        self, project_id: uuid.UUID, session: AsyncSession | None = None
    ) -> ProjectView | None: ...
