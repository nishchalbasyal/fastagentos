"""MultiAgent Manager registry operations."""

from typing import Protocol
from uuid import UUID

from pydantic import JsonValue

from agentos.infrastructure.events import Event
from agentos.pillars.multi_agent_manager.admission import (
    build_resource_request,
    effective_project_limit,
)
from agentos.pillars.multi_agent_manager.interface import (
    AgentDefinition,
    AgentInstanceRef,
    ApprovedRoster,
    Assignment,
    RecruitmentRequest,
    ResourceRequest,
    RoleRequirement,
    RosterProposal,
    RosterVersion,
    TaskAssignmentContext,
    TaskContextProvider,
    VersionSource,
)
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

    async def active_versions(self, roles: tuple[str, ...]) -> list[RosterVersion]: ...

    async def recruit(
        self, project_id: UUID, requests: tuple[RecruitmentRequest, ...]
    ) -> list[AgentInstanceRef]: ...

    async def assignment_resources(self, role: str) -> tuple[UUID, dict[str, JsonValue]] | None: ...

    async def assign(
        self,
        context: TaskAssignmentContext,
        request: ResourceRequest,
        agent_version_id: UUID,
        project_limit: int,
    ) -> Assignment: ...

    async def release(self, instance_id: UUID) -> None: ...


class MultiAgentManager:
    def __init__(
        self,
        *,
        package_catalog: _PackageCatalog,
        repository: _AgentRepository,
        task_context_provider: TaskContextProvider | None = None,
    ) -> None:
        self._package_catalog = package_catalog
        self._repository = repository
        self._task_context_provider = task_context_provider

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        return await self._repository.register_version(definition, source)

    async def propose_roster(self, plan: tuple[RoleRequirement, ...]) -> RosterProposal:
        roles = tuple(dict.fromkeys(requirement.role for requirement in plan))
        candidates = await self._repository.active_versions(roles)
        selected: dict[str, RosterVersion] = {}
        for candidate in candidates:
            current = selected.get(candidate.role)
            if (
                current is None
                or candidate.created_at > current.created_at
                or (
                    candidate.created_at == current.created_at
                    and candidate.agent_version_id < current.agent_version_id
                )
            ):
                selected[candidate.role] = candidate
        versions = {role: selected[role].agent_version_id for role in roles if role in selected}
        gaps = tuple(role for role in roles if role not in selected)
        return RosterProposal(versions_by_role=versions, gaps=gaps)

    async def recruit(self, project_id: UUID, roster: ApprovedRoster) -> list[AgentInstanceRef]:
        concurrency_limit = roster.project_max_concurrency or 3
        requests = tuple(
            RecruitmentRequest(
                role=role,
                agent_version_id=version_id,
                count=min(task_count, concurrency_limit),
            )
            for role, task_count in roster.tasks_by_role.items()
            if task_count > 0 and (version_id := roster.versions_by_role.get(role)) is not None
        )
        return await self._repository.recruit(project_id, requests)

    async def assign(self, task_id: UUID) -> Assignment:
        if self._task_context_provider is None:
            raise RuntimeError("TaskContextProvider is required for assignment")
        context = await self._task_context_provider.get_task_context(task_id)
        if context.task_id != task_id:
            raise ValueError("TaskContextProvider returned context for a different Task")
        version_resources = await self._repository.assignment_resources(context.role)
        if version_resources is None:
            return Assignment(
                task_id=task_id,
                decision="reject",
                reason="no enabled active Specialist is registered for the Task role",
            )
        agent_version_id, agent_resources = version_resources
        request = build_resource_request(context, agent_resources)
        return await self._repository.assign(
            context,
            request,
            agent_version_id,
            effective_project_limit(context),
        )

    async def release(self, instance_id: UUID) -> None:
        await self._repository.release(instance_id)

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
