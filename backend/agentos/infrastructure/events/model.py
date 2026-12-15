"""Event value objects."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, JsonValue

_TYPE_PATTERN = r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,2}$"
_ACTOR_PATTERN = r"^[a-z][a-z0-9_]*$"


class Event(BaseModel, frozen=True):
    """An event to record. Payloads are redacted before they are stored."""

    type: str = Field(pattern=_TYPE_PATTERN)
    actor: str = Field(pattern=_ACTOR_PATTERN)
    project_id: UUID | None = None
    task_id: UUID | None = None
    agent_instance_id: UUID | None = None
    session_id: UUID | None = None
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class StoredEvent(Event):
    """An event as persisted, with its commit-ordered id and timestamp."""

    id: int
    created_at: datetime
