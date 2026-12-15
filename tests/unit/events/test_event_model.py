import pytest
from pydantic import ValidationError

from agentos.infrastructure.events import Event


@pytest.mark.parametrize("event_type", ["session.started", "master.project.state_changed"])
def test_valid_types_accepted(event_type: str) -> None:
    assert Event(type=event_type, actor="master").type == event_type


@pytest.mark.parametrize("event_type", ["Session.Started", "a", "a.b.c.d", "a..b"])
def test_invalid_types_rejected(event_type: str) -> None:
    with pytest.raises(ValidationError):
        Event(type=event_type, actor="master")


def test_empty_actor_rejected() -> None:
    with pytest.raises(ValidationError):
        Event(type="session.started", actor="")


def test_event_is_frozen() -> None:
    event = Event(type="session.started", actor="master")
    with pytest.raises(ValidationError):
        event.actor = "other"  # type: ignore[misc]
