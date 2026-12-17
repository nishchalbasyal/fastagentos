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
    ApprovedTaskRoster,
    Assignment,
    RecruitmentRequest,
    ResourceRequest,
    RoleRequirement,
    RosterCandidate,
    RosterProposal,
    RosterVersion,
    TaskAssignmentContext,
    TaskContextProvider,
    TaskRequirement,
    TaskRosterEntry,
    TaskRosterProposal,
    VersionSource,
    WorkerSpec,
    WorkerSpecSource,
)
from agentos.pillars.multi_agent_manager.recruitment import rank_candidates, select_roster_entry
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

    async def roster_candidates(self) -> list[RosterCandidate]: ...

    async def recruit(
        self, project_id: UUID, requests: tuple[RecruitmentRequest, ...]
    ) -> list[AgentInstanceRef]: ...

    async def recruit_versions(
        self, project_id: UUID, requests: tuple[tuple[UUID, int], ...]
    ) -> list[AgentInstanceRef]: ...

    async def assignment_resources(self, role: str) -> tuple[UUID, dict[str, JsonValue]] | None: ...

    async def version_resources(
        self, agent_version_id: UUID
    ) -> tuple[UUID, dict[str, JsonValue]] | None: ...

    async def assign(
        self,
        context: TaskAssignmentContext,
        request: ResourceRequest,
        agent_version_id: UUID,
        project_limit: int,
    ) -> Assignment: ...

    async def release(self, instance_id: UUID) -> None: ...

    async def retire(self, instance_id: UUID) -> None: ...

    async def worker_spec_source(
        self, instance_id: UUID, context: TaskAssignmentContext
    ) -> WorkerSpecSource: ...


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

    async def propose_task_roster(self, plan: tuple[TaskRequirement, ...]) -> TaskRosterProposal:
        candidates = await self._repository.roster_candidates()
        entries: list[TaskRosterEntry] = []
        gaps: list[str] = []
        for requirement in plan:
            entry = select_roster_entry(requirement, candidates)
            entries.append(entry)
            for capability in entry.uncovered_capabilities:
                if capability not in gaps:
                    gaps.append(capability)
        return TaskRosterProposal(entries=tuple(entries), gaps=tuple(gaps))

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

    async def recruit_task_roster(
        self, project_id: UUID, roster: ApprovedTaskRoster
    ) -> list[AgentInstanceRef]:
        if any(entry.agent_version_id is None for entry in roster.entries):
            raise ValueError("cannot recruit a Workforce while a Task has a roster gap")
        concurrency_limit = roster.project_max_concurrency or 3
        task_counts: dict[UUID, int] = {}
        for entry in roster.entries:
            if entry.agent_version_id is not None:
                task_counts[entry.agent_version_id] = task_counts.get(entry.agent_version_id, 0) + 1
        requests = tuple(
            (version_id, min(count, concurrency_limit)) for version_id, count in task_counts.items()
        )
        return await self._repository.recruit_versions(project_id, requests)

    async def assign(self, task_id: UUID) -> Assignment:
        context = await self._get_task_context(task_id)
        if context.approved_agent_version_id is not None:
            version_resources = await self._repository.version_resources(
                context.approved_agent_version_id
            )
            if version_resources is None:
                return Assignment(
                    task_id=task_id,
                    decision="reject",
                    reason="the approved Specialist is no longer enabled and active",
                )
        elif context.required_capabilities:
            candidates = await self._repository.roster_candidates()
            ranked = rank_candidates(context.required_capabilities, candidates)
            if not ranked:
                return Assignment(
                    task_id=task_id,
                    decision="reject",
                    reason="no enabled active Specialist covers the Task capabilities",
                )
            version_resources = await self._repository.version_resources(ranked[0].agent_version_id)
            if version_resources is None:
                return Assignment(
                    task_id=task_id,
                    decision="reject",
                    reason="the matching Specialist is no longer enabled and active",
                )
        else:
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

    async def retire(self, instance_id: UUID) -> None:
        await self._repository.retire(instance_id)

    async def worker_spec(self, instance_id: UUID, task_id: UUID) -> WorkerSpec:
        context = await self._get_task_context(task_id)

        source = await self._repository.worker_spec_source(instance_id, context)
        package_installation_id = source.source.package_installation_id
        if package_installation_id is None:
            raise PackageInstallationError("Agent version has no installed package")
        package = await self._package_catalog.load_installed(package_installation_id)
        package_version = package.manifest.get("version")
        package_role = package.manifest.get("role")
        if (
            package.agent != source.definition.definition
            or package.instructions_body != source.definition.instructions
            or package.permissions != source.definition.permissions
            or package_version != source.definition.version
            or package_role != source.definition.role
        ):
            raise PackageConflictError("installed package does not match the registered Agent")
        if _skills_by_name(package.skills) != _skills_by_name(source.definition.skills):
            raise PackageConflictError("installed package skills do not match the registered Agent")

        definition = source.definition.definition
        model = definition.get("model")
        tools = definition.get("tools")
        resources = definition.get("resources")
        workflow_config = definition.get("workflows")
        skill_names = tuple(_string_items(definition.get("skills"), "skills"))
        if not isinstance(model, dict) or not isinstance(model.get("tier"), str):
            raise PackageInstallationError("registered Agent model tier is invalid")
        if not isinstance(tools, dict):
            raise PackageInstallationError("registered Agent tools are invalid")
        if not isinstance(resources, dict):
            raise PackageInstallationError("registered Agent resource defaults are invalid")
        if not isinstance(workflow_config, dict):
            raise PackageInstallationError("registered Agent workflow is invalid")
        default_workflow = workflow_config.get("default")
        if default_workflow is not None and not isinstance(default_workflow, str):
            raise PackageInstallationError("registered Agent workflow is invalid")
        workflow_name: str | None = None
        if context.suggested_workflow in package.workflows:
            workflow_name = context.suggested_workflow
        elif isinstance(default_workflow, str):
            workflow_name = default_workflow
        steps: list[JsonValue] = []
        if workflow_name is not None:
            workflow = package.workflows.get(workflow_name)
            if workflow is None:
                raise PackageInstallationError("registered Agent default workflow is unavailable")
            raw_steps = workflow.get("steps")
            if not isinstance(raw_steps, list):
                raise PackageInstallationError("registered Agent workflow steps are invalid")
            steps = raw_steps

        registered_skills = _skills_by_name(source.definition.skills)
        if len(set(skill_names)) != len(skill_names) or set(registered_skills) != set(skill_names):
            raise PackageConflictError("registered Agent skill names do not match its definition")
        skill_sections: list[str] = []
        for name in skill_names:
            skill = registered_skills[name]
            content = skill.get("content")
            if not isinstance(content, str):
                raise PackageInstallationError("registered Agent skill content is invalid")
            skill_sections.append(f"## Skill: {name}\n{content.rstrip()}")

        workflow_lines: list[str] = []
        for index, step in enumerate(steps, start=1):
            if not isinstance(step, dict):
                raise PackageInstallationError("registered Agent workflow step is invalid")
            step_id = step.get("id")
            instruction = step.get("instruction")
            if not isinstance(step_id, str) or not isinstance(instruction, str):
                raise PackageInstallationError("registered Agent workflow step is invalid")
            workflow_lines.append(f"{index}. {step_id}: {instruction}")

        sections = [source.definition.instructions.rstrip(), *skill_sections]
        if workflow_name is not None:
            sections.append(f"## Workflow: {workflow_name}\n" + "\n".join(workflow_lines))
        sections.append(
            "\n".join(
                (
                    "## Task",
                    f"Title: {context.title}",
                    "Acceptance criteria:",
                    *(f"- {criterion}" for criterion in context.acceptance_criteria),
                    f"Write paths: {', '.join(context.write_paths)}",
                )
            )
        )
        required_tools = _string_items(tools.get("required"), "required tools")
        optional_tools = _string_items(tools.get("optional"), "optional tools")
        return WorkerSpec(
            agent_version_id=source.agent_version_id,
            system_prompt="\n\n".join(sections) + "\n",
            skills=skill_names,
            model=model["tier"],
            tools_requested=(*required_tools, *optional_tools),
            permissions_declared=source.definition.permissions,
            default_resources=resources,
        )

    async def _get_task_context(self, task_id: UUID) -> TaskAssignmentContext:
        if self._task_context_provider is None:
            raise RuntimeError("TaskContextProvider is required for Task operations")
        context = await self._task_context_provider.get_task_context(task_id)
        if context.task_id != task_id:
            raise ValueError("TaskContextProvider returned context for a different Task")
        return context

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
        raw_capabilities = package.manifest.get("capabilities")
        if isinstance(raw_capabilities, list) and raw_capabilities:
            capabilities = tuple(str(item) for item in raw_capabilities)
        else:
            capabilities = (role,)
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
            capabilities=capabilities,
        )
        source = VersionSource(
            source=version_source,
            package_installation_id=installation_id,
            source_ref=package.installation_source_ref,
        )
        return await self.register_version(definition, source)


def _string_items(value: JsonValue | None, field: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise PackageInstallationError(f"registered Agent {field} are invalid")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise PackageInstallationError(f"registered Agent {field} are invalid")
        items.append(item)
    return tuple(items)


def _skills_by_name(skills: tuple[dict[str, JsonValue], ...]) -> dict[str, dict[str, JsonValue]]:
    result: dict[str, dict[str, JsonValue]] = {}
    for skill in skills:
        name = skill.get("name")
        if not isinstance(name, str) or name in result:
            raise PackageInstallationError("registered Agent skill content is invalid")
        result[name] = skill
    return result
