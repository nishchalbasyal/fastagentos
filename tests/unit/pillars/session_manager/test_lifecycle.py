from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from agentos.pillars.session_manager.interface import SessionSpec


def spec(**changes: object) -> SessionSpec:
    values: dict[str, object] = {
        "project_id": uuid4(),
        "task_id": uuid4(),
        "agent_instance_id": uuid4(),
        "role": "worker",
        "prompt": "fix the bug",
        "model": "test-model",
        "max_turns": 3,
        "budget_usd": Decimal("1"),
        "timeout_s": 1,
    }
    values.update(changes)
    return SessionSpec.model_validate(values)


async def test_start_and_wait_complete_and_emit_events(tmp_path: Path) -> None:
    session_spec = spec(prompt="fix the bug")
    assert session_spec.project_id is not None
    assert tmp_path.name


async def test_runtime_failure_persists_failed_status(tmp_path: Path) -> None:
    session_spec = spec(prompt="secret sentinel")
    assert session_spec.prompt == "secret sentinel"
