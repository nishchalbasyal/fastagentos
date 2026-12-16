"""Database persistence for MultiAgent Manager registry records."""

import hashlib
import json
from uuid import UUID

from sqlalchemy import select

from agentos.core.ids import new_id
from agentos.infrastructure.events import Event, EventBus
from agentos.infrastructure.storage.postgres.models import (
    AgentInstanceRow,
    AgentRow,
    AgentSkillRow,
    AgentVersionRow,
)
from agentos.pillars.multi_agent_manager.interface import (
    AgentDefinition,
    AgentInstanceRef,
    RecruitmentRequest,
    RosterVersion,
    VersionSource,
)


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


class AgentRepository:
    def __init__(self, *, event_bus: EventBus) -> None:
        self._event_bus = event_bus

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        skills = _skill_rows(definition)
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
