"""MultiAgent Manager registry operations."""

from typing import Protocol
from uuid import UUID

from agentos.infrastructure.events import Event
from agentos.pillars.multi_agent_manager.interface import AgentDefinition, VersionSource
from agentos.services.packages.interface import (
    PackageConflictError,
    PackageInstallationError,
    ValidatedPackage,
)


class _PackageCatalog(Protocol):
    async def load_installed(self, installation_id: UUID) -> ValidatedPackage: ...


class _AgentRepository(Protocol):
    async def register_version(
        self, definition: AgentDefinition, source: VersionSource
    ) -> UUID: ...


class MultiAgentManager:
    def __init__(self, *, package_catalog: _PackageCatalog, repository: _AgentRepository) -> None:
        self._package_catalog = package_catalog
        self._repository = repository

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        return await self._repository.register_version(definition, source)

    async def handle_installation_completed(self, event: Event) -> UUID:
        if event.type != "packages.installation.completed":
            raise PackageInstallationError("event is not a package installation completion")

        payload = event.payload
        installation_id_value = payload.get("installation_id")
        package_id = payload.get("package_id")
        version = payload.get("version")
        digest_sha256 = payload.get("digest_sha256")
        if not isinstance(installation_id_value, str):
            raise PackageInstallationError("package installation event payload is invalid")
        if not isinstance(package_id, str):
            raise PackageInstallationError("package installation event payload is invalid")
        if not isinstance(version, str):
            raise PackageInstallationError("package installation event payload is invalid")
        if not isinstance(digest_sha256, str):
            raise PackageInstallationError("package installation event payload is invalid")
        try:
            installation_id = UUID(installation_id_value)
        except ValueError as exc:
            raise PackageInstallationError("package installation event id is invalid") from exc

        package = await self._package_catalog.load_installed(installation_id)
        installed_package_id = package.manifest.get("id")
        installed_version = package.manifest.get("version")
        role = package.manifest.get("role")
        description = package.manifest.get("description")
        display_name = package.agent.get("display_name")
        if (
            installed_package_id != package_id
            or installed_version != version
            or package.digest_sha256 != digest_sha256
        ):
            raise PackageConflictError("installation event does not match the installed package")
        if not isinstance(role, str) or not isinstance(description, str):
            raise PackageInstallationError("installed package metadata is invalid")
        if not isinstance(display_name, str):
            raise PackageInstallationError("installed Agent definition is invalid")
        package_parts = package_id.split("/")
        if len(package_parts) != 2:
            raise PackageInstallationError("installed package identity is invalid")
        namespace, name = package_parts
        slug = name if namespace == "agentos" else package_id

        if package.installation_source is None:
            raise PackageInstallationError("installed package source is unavailable")
        version_source = "builtin" if package.installation_source == "builtin" else "package"
        definition = AgentDefinition(
            slug=slug,
            display_name=display_name,
            role=role,
            version=version,
            instructions=package.instructions_body,
            definition=package.agent,
            permissions=package.permissions,
            description=description,
            skills=package.skills,
        )
        source = VersionSource(
            source=version_source,
            package_installation_id=installation_id,
            source_ref=package.installation_source_ref,
        )
        return await self.register_version(definition, source)
