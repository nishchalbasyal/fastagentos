"""Session Manager public API."""

from agentos.pillars.session_manager.interface import (
    CheckpointId,
    CheckpointReason,
    RecoveryOutcome,
    SessionHandle,
    SessionManager,
    SessionResult,
    SessionSpec,
    SessionView,
    WorkspaceSnapshotter,
)
from agentos.pillars.session_manager.manager import SessionManager as SessionManagerImpl

__all__ = [
    "CheckpointId",
    "CheckpointReason",
    "RecoveryOutcome",
    "SessionHandle",
    "SessionManager",
    "SessionManagerImpl",
    "SessionResult",
    "SessionSpec",
    "SessionView",
    "WorkspaceSnapshotter",
]
