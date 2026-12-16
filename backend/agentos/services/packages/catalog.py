"""Re-verify installed Agent packages before they enter the registry."""

import re
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentos.infrastructure.storage.postgres.models import PackageInstallationRow
from agentos.services.packages.interface import (
    PackageConflictError,
    PackageInstallationError,
    ValidatedPackage,
)
from agentos.services.packages.validator import validate_package

_PACKAGE_ID_PART = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
_VERSION_PATH_PART = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]{0,127}$")


class PackageCatalog:
    def __init__(
        self,
        *,
        packages_root: Path,
        agentos_version: str,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._packages_root = packages_root
        self._agentos_version = agentos_version
        self._session_factory = session_factory

    async def load_installed(self, installation_id: UUID) -> ValidatedPackage:
        async with self._session_factory() as session:
            installation = await session.get(PackageInstallationRow, installation_id)
        if installation is None or installation.status != "installed":
            raise PackageInstallationError("package installation is not available")
        if installation.source not in {"builtin", "file", "hub"}:
            raise PackageInstallationError("package installation source is invalid")

        package_parts = installation.package_id.split("/")
        if len(package_parts) != 2 or any(
            _PACKAGE_ID_PART.fullmatch(part) is None for part in package_parts
        ):
            raise PackageInstallationError("package installation identity is invalid")
        if _VERSION_PATH_PART.fullmatch(installation.version) is None:
            raise PackageInstallationError("package installation version is invalid")

        expected_path = self._packages_root.joinpath(*package_parts, installation.version)
        if Path(installation.installed_path) != expected_path:
            raise PackageInstallationError("package installation path is invalid")

        package = validate_package(expected_path, self._agentos_version)
        if (
            package.digest_sha256 != installation.digest_sha256
            or package.manifest["id"] != installation.package_id
            or package.manifest["version"] != installation.version
        ):
            raise PackageConflictError("installed package does not match its recorded digest")

        return package.model_copy(
            update={
                "installation_source": installation.source,
                "installation_source_ref": installation.source_ref,
            }
        )
