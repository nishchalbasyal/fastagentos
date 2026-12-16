"""M2.3 package installation integration tests."""

import shutil
from importlib import import_module
from pathlib import Path
from types import ModuleType
from uuid import UUID

from sqlalchemy import select

from agentos.infrastructure.events import EventBus
from agentos.infrastructure.storage.postgres.engine import (
    create_engine,
    create_session_factory,
)
from agentos.infrastructure.storage.postgres.models import PackageInstallationRow

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _installer_api() -> ModuleType:
    return import_module("agentos.services.packages.installer")


class _Approval:
    async def approve_installation(self, package_id: str, version: str, digest_sha256: str) -> bool:
        return True


async def test_reference_package_installs_and_records_installation(
    migrated_db_url: str, tmp_path: Path
) -> None:
    installer_api = _installer_api()
    engine = create_engine(migrated_db_url)
    session_factory = create_session_factory(engine)
    event_bus = EventBus(session_factory)
    recorder = installer_api.EventBusInstallationRecorder(event_bus)
    source = tmp_path / "frontend-developer"
    shutil.copytree(_REPO_ROOT / "agent_templates" / "frontend-developer", source)
    installer = installer_api.PackageInstaller(
        packages_root=tmp_path / "packages",
        agentos_version="0.1.0",
        approval_port=_Approval(),
        recorder=recorder,
    )
    try:
        installed = await installer.install(
            source,
            source="builtin",
            source_ref="agent_templates/frontend-developer",
        )
        async with session_factory() as session:
            rows = list((await session.scalars(select(PackageInstallationRow))).all())
        events = await event_bus.replay()
    finally:
        await engine.dispose()

    assert len(rows) == 1
    row = rows[0]
    assert row.id == UUID(str(installed.installation_id))
    assert row.package_id == "agentos/frontend-developer"
    assert row.version == "0.1.0"
    assert row.digest_sha256 == installed.digest_sha256
    assert row.source == "builtin"
    assert row.source_ref == "agent_templates/frontend-developer"
    assert row.installed_path == str(installed.installed_path)

    assert len(events) == 1
    event = events[0]
    assert event.type == "packages.installation.completed"
    assert event.actor == "packages"
    assert event.payload == {
        "installation_id": str(row.id),
        "package_id": row.package_id,
        "version": row.version,
        "digest_sha256": row.digest_sha256,
    }
