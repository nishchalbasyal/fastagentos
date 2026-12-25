"""Tests for deterministic Roster proposals and recruitment."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import JsonValue

from agentos.pillars.multi_agent_manager.interface import (
    AgentDefinition,
    AgentInstanceRef,
    ApprovedRoster,
    Assignment,
    RecruitmentRequest,
    ResourceRequest,
    RoleRequirement,
    RosterCandidate,
    RosterProposal,
    RosterVersion,
    TaskAssignmentContext,
    VersionSource,
    WorkerSpecSource,
)
from agentos.pillars.multi_agent_manager.manager import MultiAgentManager
from agentos.services.packages.interface import ValidatedPackage

_PROJECT_ID = UUID("01890000-0000-7000-8000-000000000201")
_VERSION_A = UUID("01890000-0000-7000-8000-000000000202")
_VERSION_B = UUID("01890000-0000-7000-8000-000000000203")
_VERSION_C = UUID("01890000-0000-7000-8000-000000000204")
_INSTANCE_IDS = (
    UUID("01890000-0000-7000-8000-000000000205"),
    UUID("01890000-0000-7000-8000-000000000206"),
    UUID("01890000-0000-7000-8000-000000000207"),
)
_CREATED = datetime(2026, 12, 16, tzinfo=UTC)


class _Catalog:
    async def load_installed(self, installation_id: UUID) -> ValidatedPackage:
        raise AssertionError("roster operations do not load packages")


class _Repository:
    def __init__(
        self,
        candidates: list[tuple[str, UUID, datetime]],
        *,
        active_version_ids: set[UUID] | None = None,
    ) -> None:
        self.candidates = candidates
        self.active_version_ids = (
            active_version_ids
            if active_version_ids is not None
            else {candidate[1] for candidate in candidates}
        )
        self.recruitment_requests: list[tuple[UUID, tuple[tuple[str, UUID, int], ...]]] = []
        self.recruitment_events: list[tuple[UUID, UUID]] = []

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        raise AssertionError("roster operations do not register packages")

    async def active_versions(self, roles: tuple[str, ...]) -> list[RosterVersion]:
        return [
            RosterVersion(role=role, agent_version_id=version_id, created_at=created_at)
            for role, version_id, created_at in self.candidates
            if role in roles
        ]

    async def recruit(
        self, project_id: UUID, requests: tuple[RecruitmentRequest, ...]
    ) -> list[AgentInstanceRef]:
        from agentos.pillars.multi_agent_manager.repositories import UnknownAgentVersion

        request_values = tuple(
            (request.role, request.agent_version_id, request.count) for request in requests
        )
        self.recruitment_requests.append((project_id, request_values))
        instances: list[AgentInstanceRef] = []
        for request in requests:
            if request.agent_version_id not in self.active_version_ids:
                raise UnknownAgentVersion("Agent version is unavailable")
            for _ in range(request.count):
                instance_id = _INSTANCE_IDS[len(instances)]
                instances.append(
                    AgentInstanceRef(
                        id=instance_id,
                        project_id=project_id,
                        agent_version_id=request.agent_version_id,
                        display_name=f"{request.role} Specialist",
                        role=request.role,
                        status="idle",
                    )
                )
                self.recruitment_events.append((project_id, instance_id))
        return instances

    async def roster_candidates(self) -> list[RosterCandidate]:
        raise AssertionError("this test does not use capability recruitment")

    async def recruit_versions(
        self, project_id: UUID, requests: tuple[tuple[UUID, int], ...]
    ) -> list[AgentInstanceRef]:
        raise AssertionError("this test does not use capability recruitment")

    async def version_resources(
        self, agent_version_id: UUID
    ) -> tuple[UUID, dict[str, JsonValue]] | None:
        raise AssertionError("this test does not use capability recruitment")

    async def assignment_resources(self, role: str) -> tuple[UUID, dict[str, JsonValue]] | None:
        raise AssertionError("roster operations do not assign Tasks")

    async def assign(
        self,
        context: TaskAssignmentContext,
        request: ResourceRequest,
        agent_version_id: UUID,
        project_limit: int,
    ) -> Assignment:
        raise AssertionError("roster operations do not assign Tasks")

    async def release(self, instance_id: UUID) -> None:
        raise AssertionError("roster operations do not release Specialists")

    async def retire(self, instance_id: UUID) -> None:
        raise AssertionError("roster operations do not retire Specialists")

    async def worker_spec_source(
        self, instance_id: UUID, context: TaskAssignmentContext
    ) -> WorkerSpecSource:
        raise AssertionError("roster operations do not build WorkerSpecs")


def _manager(
    candidates: list[tuple[str, UUID, datetime]],
    *,
    active_version_ids: set[UUID] | None = None,
) -> tuple[MultiAgentManager, _Repository]:
    repository = _Repository(candidates, active_version_ids=active_version_ids)
    return MultiAgentManager(package_catalog=_Catalog(), repository=repository), repository


@pytest.mark.asyncio
async def test_roster_uses_latest_active_version_for_each_distinct_role() -> None:
    manager, _repository = _manager(
        [
            ("frontend", _VERSION_A, _CREATED),
            ("frontend", _VERSION_B, _CREATED.replace(day=17)),
            ("backend", _VERSION_C, _CREATED),
        ]
    )

    proposal = await manager.propose_roster(
        (
            RoleRequirement(role="frontend", task_count=2),
            RoleRequirement(role="backend", task_count=1),
            RoleRequirement(role="frontend", task_count=4),
        )
    )

    assert proposal == RosterProposal(
        versions_by_role={"frontend": _VERSION_B, "backend": _VERSION_C}
    )


@pytest.mark.asyncio
async def test_roster_reports_gaps_for_missing_or_disabled_roles() -> None:
    manager, _repository = _manager([("frontend", _VERSION_A, _CREATED)])

    proposal = await manager.propose_roster(
        (
            RoleRequirement(role="frontend", task_count=1),
            RoleRequirement(role="backend", task_count=1),
            RoleRequirement(role="reviewer", task_count=0),
        )
    )

    assert proposal.versions_by_role == {"frontend": _VERSION_A}
    assert proposal.gaps == ("backend", "reviewer")


@pytest.mark.asyncio
async def test_roster_selection_is_deterministic_for_equal_timestamps() -> None:
    manager, _repository = _manager(
        [
            ("frontend", _VERSION_B, _CREATED),
            ("frontend", _VERSION_A, _CREATED),
        ]
    )

    first = await manager.propose_roster((RoleRequirement(role="frontend", task_count=1),))
    second = await manager.propose_roster((RoleRequirement(role="frontend", task_count=1),))

    assert first.versions_by_role == second.versions_by_role == {"frontend": _VERSION_A}


@pytest.mark.asyncio
async def test_recruit_creates_only_approved_roster_instances() -> None:
    manager, repository = _manager(
        [
            ("frontend", _VERSION_A, _CREATED),
            ("backend", _VERSION_B, _CREATED),
        ]
    )
    roster = ApprovedRoster(
        versions_by_role={"frontend": _VERSION_A, "backend": _VERSION_B, "reviewer": _VERSION_C},
        tasks_by_role={"frontend": 5, "backend": 1},
        project_max_concurrency=2,
    )

    instances = await manager.recruit(_PROJECT_ID, roster)

    assert repository.recruitment_requests == [
        (
            _PROJECT_ID,
            (("frontend", _VERSION_A, 2), ("backend", _VERSION_B, 1)),
        )
    ]
    assert len(instances) == 3
    assert all(instance.status == "idle" for instance in instances)


@pytest.mark.asyncio
async def test_recruit_rejects_unknown_or_disabled_version() -> None:
    manager, _repository = _manager([], active_version_ids=set())
    roster = ApprovedRoster(
        versions_by_role={"frontend": _VERSION_A},
        tasks_by_role={"frontend": 1},
    )

    from agentos.pillars.multi_agent_manager.repositories import UnknownAgentVersion

    with pytest.raises(UnknownAgentVersion):
        await manager.recruit(_PROJECT_ID, roster)


@pytest.mark.asyncio
async def test_recruit_emits_event_in_same_transaction() -> None:
    manager, repository = _manager([("frontend", _VERSION_A, _CREATED)])
    roster = ApprovedRoster(
        versions_by_role={"frontend": _VERSION_A},
        tasks_by_role={"frontend": 2},
    )

    instances = await manager.recruit(_PROJECT_ID, roster)

    assert repository.recruitment_events == [(_PROJECT_ID, instance.id) for instance in instances]
    assert len(repository.recruitment_requests) == 1
