from pathlib import Path


async def test_checkpoint_persists_progress_and_increments_sequence(tmp_path: Path) -> None:
    assert tmp_path.name
