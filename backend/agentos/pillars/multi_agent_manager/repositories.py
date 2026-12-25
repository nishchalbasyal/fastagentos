"""Database persistence for MultiAgent Manager registry records."""

import hashlib
import json
from uuid import UUID

from pydantic import JsonValue, TypeAdapter
from sqlalchemy import func, select, text

from agentos.core.ids import new_id
from agentos.infrastructure.events import Event, EventBus
from agentos.infrastructure.storage.postgres.models import (
    AgentInstanceRow,
    AgentRow,
    AgentSkillRow,
    AgentVersionRow,
    EventRow,
)
from agentos.pillars.multi_agent_manager.admission import decide_admission
from agentos.pillars.multi_agent_manager.interface import (
    AgentDefinition,
    AgentInstanceRef,
    Assignment,
    RecruitmentRequest,
    ResourceRequest,
    RosterCandidate,
    RosterVersion,
    TaskAssignmentContext,
    VersionSource,
    WorkerSpecSource,
)

_RESOURCE_DECLARATIONS = TypeAdapter(dict[str, JsonValue])
_JSON_OBJECT = TypeAdapter(dict[str, JsonValue])
_PROJECT_ASSIGNMENT_LOCK_KEY = 0x4D324D33


class AgentVersionConflict(ValueError):
    """A registered Agent version cannot be replaced with different content."""


class UnknownAgentVersion(ValueError):
    """A recruitment request names an unknown, disabled, or mismatched Agent version."""


def _skill_rows(definition: AgentDefinition) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen_names: set[str] = set()
    for skill in definition.skills:
        name = skill.get("name")
        description = skill.get("description")
        content = skill.get("content")
        content_sha256 = skill.get("content_sha256")
        if not isinstance(name, str):
            raise AgentVersionConflict("Agent skill content is invalid")
        if not isinstance(description, str):
            raise AgentVersionConflict("Agent skill content is invalid")
        if not isinstance(content, str):
            raise AgentVersionConflict("Agent skill content is invalid")
        if not isinstance(content_sha256, str):
            raise AgentVersionConflict("Agent skill content is invalid")
        if name in seen_names:
            raise AgentVersionConflict("Agent version contains duplicate skill names")
        actual_digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if content_sha256 != actual_digest:
            raise AgentVersionConflict("Agent skill content does not match its digest")
        seen_names.add(name)
        rows.append(
            {
                "name": name,
                "description": description,
                "content": content,
                "content_sha256": actual_digest,
            }
        )
    return sorted(rows, key=lambda skill: skill["name"])


def _content_sha256(definition: AgentDefinition, skills: list[dict[str, str]]) -> str:
    content = json.dumps(
        {
            "definition": definition.definition,
            "instructions": definition.instructions,
            "skills": [
                {"name": skill["name"], "content_sha256": skill["content_sha256"]}
                for skill in skills
            ],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _agent_origin(source: VersionSource) -> str:
    if source.source == "builtin":
        return "builtin"
    if source.source == "manual":
        return "local"
    return "installed"


def _normal_capabilities(definition: AgentDefinition) -> tuple[str, ...]:
    return tuple(definition.capabilities) or (definition.role,)


class AgentRepository:
    def __init__(self, *, event_bus: EventBus) -> None:
        self._event_bus = event_bus

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        skills = _skill_rows(definition)
        capabilities = _normal_capabilities(definition)
        content_sha256 = _content_sha256(definition, skills)
        async with self._event_bus.transaction() as transaction:
            agent_result = await transaction.session.execute(
                select(AgentRow).where(AgentRow.slug == definition.slug).with_for_update()
            )
            agent = agent_result.scalar_one_or_none()
            if agent is None:
                agent_id = new_id()
                agent = AgentRow(
                    id=agent_id,
                    slug=definition.slug,
                    display_name=definition.display_name,
                    role=definition.role,
                    description=definition.description,
                    origin=_agent_origin(source),
                )
                transaction.session.add(agent)
                await transaction.session.flush()
            else:
                agent_id = agent.id
                if agent.role != definition.role or agent.origin != _agent_origin(source):
                    raise AgentVersionConflict("registered Agent identity is immutable")

            version_result = await transaction.session.execute(
                select(AgentVersionRow)
                .where(
                    AgentVersionRow.agent_id == agent_id,
                    AgentVersionRow.version == definition.version,
                )
                .with_for_update()
            )
            existing = version_result.scalar_one_or_none()
            if existing is not None:
                if existing.content_sha256 != content_sha256:
                    raise AgentVersionConflict("Agent version content is immutable")
                existing_capabilities = tuple(existing.capabilities) or (agent.role,)
                if existing_capabilities != capabilities:
                    raise AgentVersionConflict("Agent version capabilities are immutable")
                return existing.id

            version_id = new_id()
            transaction.session.add(
                AgentVersionRow(
                    id=version_id,
                    agent_id=agent_id,
                    version=definition.version,
                    instructions=definition.instructions,
                    definition=definition.definition,
                    permissions=definition.permissions,
                    capabilities=list(capabilities),
                    content_sha256=content_sha256,
                    source=source.source,
                    package_installation_id=source.package_installation_id,
                )
            )
            await transaction.session.flush()
            for skill in skills:
                transaction.session.add(
                    AgentSkillRow(
                        id=new_id(),
                        agent_version_id=version_id,
                        name=skill["name"],
                        description=skill["description"],
                        content=skill["content"],
                        content_sha256=skill["content_sha256"],
                    )
                )
            await transaction.session.flush()
            await transaction.record(
                Event(
                    type="workforce.version.registered",
                    actor="multi_agent_manager",
                    payload={
                        "agent_id": str(agent_id),
                        "agent_version_id": str(version_id),
                        "slug": definition.slug,
                        "version": definition.version,
                        "source": source.source,
                    },
                )
            )
            return version_id

    async def active_versions(self, roles: tuple[str, ...]) -> list[RosterVersion]:
        if not roles:
            return []
        async with self._event_bus.transaction() as transaction:
            result = await transaction.session.execute(
                select(AgentRow.role, AgentVersionRow.id, AgentVersionRow.created_at)
                .join(AgentVersionRow, AgentVersionRow.agent_id == AgentRow.id)
                .where(
                    AgentRow.role.in_(roles),
                    AgentRow.enabled.is_(True),
                    AgentVersionRow.status == "active",
                )
                .order_by(
                    AgentRow.role,
                    AgentVersionRow.created_at.desc(),
                    AgentVersionRow.id.asc(),
                )
            )
            return [
                RosterVersion(
                    role=role,
                    agent_version_id=version_id,
                    created_at=created_at,
                )
                for role, version_id, created_at in result.all()
            ]

    async def roster_candidates(self) -> list[RosterCandidate]:
        async with self._event_bus.transaction() as transaction:
            result = await transaction.session.execute(
                select(AgentRow, AgentVersionRow)
                .join(AgentVersionRow, AgentVersionRow.agent_id == AgentRow.id)
                .where(AgentRow.enabled.is_(True), AgentVersionRow.status == "active")
                .order_by(AgentVersionRow.created_at.desc(), AgentVersionRow.id.asc())
            )
            rows = result.all()
        history = await self._evaluation_history()
        candidates: list[RosterCandidate] = []
        for agent, version in rows:
            model = version.definition.get("model")
            tier = model.get("tier") if isinstance(model, dict) else None
            if tier not in {"fast", "default", "deep"}:
                tier = "default"
            capabilities = tuple(version.capabilities) or (agent.role,)
            passes, other = history.get(version.id, (0, 0))
            candidates.append(
                RosterCandidate(
                    agent_version_id=version.id,
                    role=agent.role,
                    display_name=agent.display_name,
                    capabilities=capabilities,
                    model_tier=tier,
                    created_at=version.created_at,
                    permissions=_JSON_OBJECT.validate_python(version.permissions),
                    evaluation_passes=passes,
                    evaluation_other=other,
                )
            )
        return candidates

    async def _evaluation_history(self) -> dict[UUID, tuple[int, int]]:
        """Count Feedback Agent verdicts per Agent version from the public event bus."""
        assigned: dict[UUID, UUID] = {}
        counts: dict[UUID, list[int]] = {}
        after_id = 0
        while True:
            events = await self._event_bus.replay(after_id=after_id, limit=1000)
            if not events:
                break
            for event in events:
                after_id = event.id
                if event.type == "workforce.agent.assigned" and event.task_id is not None:
                    raw_version = event.payload.get("agent_version_id")
                    if isinstance(raw_version, str):
                        try:
                            assigned[event.task_id] = UUID(raw_version)
                        except ValueError:
                            continue
                elif event.type == "feedback.evaluation.completed" and event.task_id is not None:
                    version_id = assigned.get(event.task_id)
                    verdict = event.payload.get("verdict")
                    if version_id is None or not isinstance(verdict, str):
                        continue
                    pass_count, other_count = counts.get(version_id, [0, 0])
                    if verdict == "pass":
                        pass_count += 1
                    else:
                        other_count += 1
                    counts[version_id] = [pass_count, other_count]
            if len(events) < 1000:
                break
        return {version_id: (pair[0], pair[1]) for version_id, pair in counts.items()}

    async def assignment_resources(self, role: str) -> tuple[UUID, dict[str, JsonValue]] | None:
        async with self._event_bus.transaction() as transaction:
            result = await transaction.session.execute(
                select(AgentVersionRow, AgentRow)
                .join(AgentRow, AgentRow.id == AgentVersionRow.agent_id)
                .where(
                    AgentRow.role == role,
                    AgentRow.enabled.is_(True),
                    AgentVersionRow.status == "active",
                )
                .order_by(AgentVersionRow.created_at.desc(), AgentVersionRow.id.asc())
                .limit(1)
            )
            version_and_agent = result.one_or_none()
            if version_and_agent is None:
                return None
            version, _agent = version_and_agent
            resources = version.definition.get("resources")
            if not isinstance(resources, dict):
                raise ValueError("active Agent version has no resource declarations")
            return version.id, _RESOURCE_DECLARATIONS.validate_python(resources)

    async def version_resources(
        self, agent_version_id: UUID
    ) -> tuple[UUID, dict[str, JsonValue]] | None:
        async with self._event_bus.transaction() as transaction:
            result = await transaction.session.execute(
                select(AgentVersionRow)
                .join(AgentRow, AgentRow.id == AgentVersionRow.agent_id)
                .where(
                    AgentVersionRow.id == agent_version_id,
                    AgentVersionRow.status == "active",
                    AgentRow.enabled.is_(True),
                )
            )
            version = result.scalar_one_or_none()
            if version is None:
                return None
            resources = version.definition.get("resources")
            if not isinstance(resources, dict):
                raise ValueError("active Agent version has no resource declarations")
            return version.id, _RESOURCE_DECLARATIONS.validate_python(resources)

    async def assign(
        self,
        context: TaskAssignmentContext,
        request: ResourceRequest,
        agent_version_id: UUID,
        project_limit: int,
    ) -> Assignment:
        async with self._event_bus.transaction() as transaction:
            await transaction.session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key, hashtext(:project_id))"),
                {
                    "lock_key": _PROJECT_ASSIGNMENT_LOCK_KEY,
                    "project_id": str(context.project_id),
                },
            )
            working_count = await transaction.session.scalar(
                select(func.count(AgentInstanceRow.id)).where(
                    AgentInstanceRow.project_id == context.project_id,
                    AgentInstanceRow.status == "working",
                )
            )
            if working_count is None:
                raise RuntimeError("working instance count query returned no result")
            admission = decide_admission(request, working_count, project_limit)
            if admission.decision != "launch":
                return Assignment(
                    task_id=context.task_id,
                    decision=admission.decision,
                    reason=admission.reason,
                )

            result = await transaction.session.execute(
                select(AgentInstanceRow, AgentRow)
                .join(AgentVersionRow, AgentVersionRow.id == AgentInstanceRow.agent_version_id)
                .join(AgentRow, AgentRow.id == AgentVersionRow.agent_id)
                .where(
                    AgentInstanceRow.project_id == context.project_id,
                    AgentInstanceRow.status == "idle",
                    AgentInstanceRow.agent_version_id == agent_version_id,
                    AgentVersionRow.status == "active",
                    AgentRow.enabled.is_(True),
                )
                .order_by(AgentInstanceRow.created_at, AgentInstanceRow.id)
                .with_for_update(of=AgentInstanceRow, skip_locked=True)
                .limit(1)
            )
            instance_and_agent = result.one_or_none()
            if instance_and_agent is None:
                return Assignment(
                    task_id=context.task_id,
                    decision="queue",
                    reason="no idle Specialist is available for the Task role",
                )
            instance, _agent = instance_and_agent
            instance.status = "working"
            await transaction.session.flush()
            await transaction.record(
                Event(
                    type="workforce.agent.assigned",
                    actor="multi_agent_manager",
                    project_id=context.project_id,
                    task_id=context.task_id,
                    agent_instance_id=instance.id,
                    payload={"agent_version_id": str(agent_version_id)},
                )
            )
            return Assignment(
                task_id=context.task_id,
                agent_instance_id=instance.id,
                decision="launch",
                reason=admission.reason,
            )

    async def release(self, instance_id: UUID) -> None:
        async with self._event_bus.transaction() as transaction:
            instance = await transaction.session.scalar(
                select(AgentInstanceRow).where(AgentInstanceRow.id == instance_id).with_for_update()
            )
            if instance is None or instance.status != "working":
                return
            instance.status = "idle"
            await transaction.session.flush()
            await transaction.record(
                Event(
                    type="workforce.agent.released",
                    actor="multi_agent_manager",
                    project_id=instance.project_id,
                    agent_instance_id=instance_id,
                )
            )

    async def retire(self, instance_id: UUID) -> None:
        async with self._event_bus.transaction() as transaction:
            instance = await transaction.session.scalar(
                select(AgentInstanceRow).where(AgentInstanceRow.id == instance_id).with_for_update()
            )
            if instance is None or instance.status == "retired":
                return
            instance.status = "retired"
            await transaction.session.flush()
            await transaction.record(
                Event(
                    type="workforce.agent.retired",
                    actor="multi_agent_manager",
                    project_id=instance.project_id,
                    agent_instance_id=instance_id,
                )
            )

    async def worker_spec_source(
        self, instance_id: UUID, context: TaskAssignmentContext
    ) -> WorkerSpecSource:
        async with self._event_bus.transaction() as transaction:
            result = await transaction.session.execute(
                select(AgentInstanceRow, AgentVersionRow, AgentRow)
                .join(AgentVersionRow, AgentVersionRow.id == AgentInstanceRow.agent_version_id)
                .join(AgentRow, AgentRow.id == AgentVersionRow.agent_id)
                .where(
                    AgentInstanceRow.id == instance_id,
                    AgentInstanceRow.project_id == context.project_id,
                    AgentInstanceRow.status == "working",
                )
                .with_for_update(of=AgentInstanceRow)
            )
            instance_version_agent = result.one_or_none()
            if instance_version_agent is None:
                raise ValueError(
                    "Specialist instance is not working on the Task's Project and role"
                )
            _instance, version, agent = instance_version_agent
            last_assignment_event = await transaction.session.scalar(
                select(EventRow)
                .where(
                    EventRow.agent_instance_id == instance_id,
                    EventRow.type.in_(
                        {
                            "workforce.agent.assigned",
                            "workforce.agent.released",
                            "workforce.agent.retired",
                        }
                    ),
                )
                .order_by(EventRow.id.desc())
                .limit(1)
            )
            if (
                last_assignment_event is None
                or last_assignment_event.type != "workforce.agent.assigned"
                or last_assignment_event.task_id != context.task_id
            ):
                raise ValueError("Specialist instance is not assigned to the requested Task")
            skill_rows = (
                await transaction.session.scalars(
                    select(AgentSkillRow)
                    .where(AgentSkillRow.agent_version_id == version.id)
                    .order_by(AgentSkillRow.name)
                )
            ).all()
            definition = AgentDefinition(
                slug=agent.slug,
                display_name=agent.display_name,
                role=agent.role,
                version=version.version,
                instructions=version.instructions,
                definition=_JSON_OBJECT.validate_python(version.definition),
                permissions=_JSON_OBJECT.validate_python(version.permissions),
                description=agent.description,
                capabilities=tuple(version.capabilities) or (agent.role,),
                skills=tuple(
                    {
                        "name": skill.name,
                        "description": skill.description,
                        "content": skill.content,
                        "content_sha256": skill.content_sha256,
                    }
                    for skill in skill_rows
                ),
            )
            return WorkerSpecSource(
                agent_version_id=version.id,
                definition=definition,
                source=VersionSource(
                    source=version.source,
                    package_installation_id=version.package_installation_id,
                ),
            )

    async def recruit_versions(
        self, project_id: UUID, requests: tuple[tuple[UUID, int], ...]
    ) -> list[AgentInstanceRef]:
        instances: list[AgentInstanceRef] = []
        async with self._event_bus.transaction() as transaction:
            for agent_version_id, count in requests:
                result = await transaction.session.execute(
                    select(AgentVersionRow, AgentRow)
                    .join(AgentRow, AgentRow.id == AgentVersionRow.agent_id)
                    .where(
                        AgentVersionRow.id == agent_version_id,
                        AgentVersionRow.status == "active",
                        AgentRow.enabled.is_(True),
                    )
                    .with_for_update()
                )
                version_and_agent = result.one_or_none()
                if version_and_agent is None:
                    raise UnknownAgentVersion(
                        "recruitment requires an enabled Agent and active Agent version"
                    )
                version, agent = version_and_agent
                for _ in range(count):
                    instance_id = new_id()
                    transaction.session.add(
                        AgentInstanceRow(
                            id=instance_id,
                            project_id=project_id,
                            agent_version_id=version.id,
                            display_name=agent.display_name,
                            status="idle",
                        )
                    )
                    await transaction.session.flush()
                    instances.append(
                        AgentInstanceRef(
                            id=instance_id,
                            project_id=project_id,
                            agent_version_id=version.id,
                            display_name=agent.display_name,
                            role=agent.role,
                            status="idle",
                        )
                    )
                    await transaction.record(
                        Event(
                            type="workforce.agent.recruited",
                            actor="multi_agent_manager",
                            project_id=project_id,
                            agent_instance_id=instance_id,
                            payload={"agent_version_id": str(version.id)},
                        )
                    )
        return instances

    async def recruit(
        self, project_id: UUID, requests: tuple[RecruitmentRequest, ...]
    ) -> list[AgentInstanceRef]:
        instances: list[AgentInstanceRef] = []
        async with self._event_bus.transaction() as transaction:
            for request in requests:
                result = await transaction.session.execute(
                    select(AgentVersionRow, AgentRow)
                    .join(AgentRow, AgentRow.id == AgentVersionRow.agent_id)
                    .where(
                        AgentVersionRow.id == request.agent_version_id,
                        AgentVersionRow.status == "active",
                        AgentRow.enabled.is_(True),
                        AgentRow.role == request.role,
                    )
                    .with_for_update()
                )
                version_and_agent = result.one_or_none()
                if version_and_agent is None:
                    raise UnknownAgentVersion(
                        "recruitment requires an enabled Agent and active matching version"
                    )
                version, agent = version_and_agent
                for _ in range(request.count):
                    instance_id = new_id()
                    transaction.session.add(
                        AgentInstanceRow(
                            id=instance_id,
                            project_id=project_id,
                            agent_version_id=version.id,
                            display_name=agent.display_name,
                            status="idle",
                        )
                    )
                    await transaction.session.flush()
                    instance = AgentInstanceRef(
                        id=instance_id,
                        project_id=project_id,
                        agent_version_id=version.id,
                        display_name=agent.display_name,
                        role=agent.role,
                        status="idle",
                    )
                    instances.append(instance)
                    await transaction.record(
                        Event(
                            type="workforce.agent.recruited",
                            actor="multi_agent_manager",
                            project_id=project_id,
                            agent_instance_id=instance_id,
                            payload={"agent_version_id": str(version.id)},
                        )
                    )
        return instances
