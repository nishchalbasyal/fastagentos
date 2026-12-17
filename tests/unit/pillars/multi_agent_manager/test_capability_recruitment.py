"""Capability-based recruitment: deterministic ranking, gaps and optional workflows."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import JsonValue

from agentos.pillars.multi_agent_manager.interface import (
    AgentDefinition,
    AgentInstanceRef,
    ApprovedTaskRoster,
    Assignment,
    RecruitmentRequest,
    ResourceRequest,
    RosterCandidate,
    RosterVersion,
    TaskAssignmentContext,
    TaskRequirement,
    TaskRosterEntry,
    VersionSource,
    WorkerSpecSource,
)
from agentos.pillars.multi_agent_manager.manager import MultiAgentManager
from agentos.pillars.multi_agent_manager.recruitment import rank_candidates, select_roster_entry
from agentos.services.packages.interface import ValidatedPackage
from agentos.services.packages.validator import validate_package

_REPO_ROOT = Path(__file__).resolve().parents[4]
_INSTALLATION_ID = UUID("01890000-0000-7000-8000-000000000401")
_VERSION_A = UUID("01890000-0000-7000-8000-000000000402")
_VERSION_B = UUID("01890000-0000-7000-8000-000000000403")
_VERSION_C = UUID("01890000-0000-7000-8000-000000000404")
_CREATED = datetime(2026, 12, 16, tzinfo=UTC)
_RESOURCES: dict[str, JsonValue] = {
    "cpu": 1.0,
    "memory_mb": 1024,
    "disk_mb": 2048,
    "gpu": "none",
    "timeout_s": 600,
}


def candidate(
    version_id: UUID,
    capabilities: tuple[str, ...],
    *,
    tier: str = "default",
    created_at: datetime = _CREATED,
    passes: int = 0,
    other: int = 0,
    role: str = "specialist",
) -> RosterCandidate:
    return RosterCandidate(
        agent_version_id=version_id,
        role=role,
        capabilities=capabilities,
        model_tier=tier,
        created_at=created_at,
        permissions={"filesystem": {"read": ["workspace"]}},
        evaluation_passes=passes,
        evaluation_other=other,
    )


@pytest.mark.parametrize(
    ("candidates", "expected"),
    [
        # Coverage first: two capabilities beats one, even with worse history/cost.
        (
            [
                candidate(_VERSION_A, ("react",), tier="fast", passes=5),
                candidate(_VERSION_B, ("react", "css"), tier="deep", other=4),
            ],
            _VERSION_B,
        ),
        # Evaluation history: more passes wins over cost and newer version.
        (
            [
                candidate(_VERSION_A, ("react",), tier="fast", passes=4, created_at=_CREATED),
                candidate(
                    _VERSION_B,
                    ("react",),
                    tier="deep",
                    passes=1,
                    created_at=_CREATED + timedelta(days=2),
                ),
            ],
            _VERSION_A,
        ),
        # Model tier cost: fast beats default beats deep on an equal history.
        (
            [
                candidate(_VERSION_A, ("react",), tier="deep"),
                candidate(_VERSION_B, ("react",), tier="fast"),
                candidate(_VERSION_C, ("react",), tier="default"),
            ],
            _VERSION_B,
        ),
        # Newest version wins when coverage, history and cost tie.
        (
            [
                candidate(_VERSION_A, ("react",), created_at=_CREATED),
                candidate(_VERSION_B, ("react",), created_at=_CREATED + timedelta(days=1)),
            ],
            _VERSION_B,
        ),
        # Equal timestamps tie-break deterministically by version id.
        (
            [
                candidate(_VERSION_B, ("react",), created_at=_CREATED),
                candidate(_VERSION_A, ("react",), created_at=_CREATED),
            ],
            _VERSION_A,
        ),
    ],
    ids=["coverage", "evaluation-history", "tier-cost", "newest", "id-tie"],
)
def test_ranking_is_deterministic_for_each_tie_breaker(
    candidates: list[RosterCandidate], expected: UUID
) -> None:
    required: tuple[str, ...] = ("react",)
    if expected == _VERSION_B and len(candidates) == 2 and candidates[0].evaluation_passes == 5:
        required = ("react", "css")
    ranked = rank_candidates(required, candidates)
    assert ranked[0].agent_version_id == expected
    assert rank_candidates(required, list(reversed(candidates)))[0].agent_version_id == expected


def test_ranking_excludes_rejected_versions_and_reports_gaps() -> None:
    candidates = [
        candidate(_VERSION_A, ("frontend-developer",), role="frontend-developer"),
        candidate(_VERSION_B, ("frontend-developer",), role="legacy"),
    ]
    requirement = TaskRequirement(
        task_id=UUID("01890000-0000-7000-8000-000000000405"),
        required_capabilities=("frontend-developer",),
        excluded_agent_version_ids=(_VERSION_A,),
    )
    entry = select_roster_entry(requirement, candidates)
    assert entry.agent_version_id == _VERSION_B
    assert entry.uncovered_capabilities == ()

    requirement = requirement.model_copy(
        update={"excluded_agent_version_ids": (_VERSION_A, _VERSION_B)}
    )
    entry = select_roster_entry(requirement, candidates)
    assert entry.agent_version_id is None
    assert entry.uncovered_capabilities == ("frontend-developer",)


class _Catalog:
    def __init__(self, package: ValidatedPackage | None = None) -> None:
        self.package = package

    async def load_installed(self, installation_id: UUID) -> ValidatedPackage:
        assert self.package is not None
        return self.package


class _CapabilityRepository:
    def __init__(self, candidates: list[RosterCandidate]) -> None:
        self.candidates = candidates
        self.recruited: list[tuple[UUID, tuple[tuple[UUID, int], ...]]] = []

    async def register_version(self, definition: AgentDefinition, source: VersionSource) -> UUID:
        raise AssertionError("not used")

    async def active_versions(self, roles: tuple[str, ...]) -> list[RosterVersion]:
        raise AssertionError("not used")

    async def roster_candidates(self) -> list[RosterCandidate]:
        return list(self.candidates)

    async def recruit(
        self, project_id: UUID, requests: tuple[RecruitmentRequest, ...]
    ) -> list[AgentInstanceRef]:
        raise AssertionError("not used")

    async def recruit_versions(
        self, project_id: UUID, requests: tuple[tuple[UUID, int], ...]
    ) -> list[AgentInstanceRef]:
        self.recruited.append((project_id, requests))
        return [
            AgentInstanceRef(
                id=UUID(int=index + 1),
                project_id=project_id,
                agent_version_id=version_id,
                display_name="Specialist",
                role="specialist",
                status="idle",
            )
            for index, (version_id, count) in enumerate(requests)
            for _ in range(count)
        ]

    async def assignment_resources(self, role: str) -> tuple[UUID, dict[str, JsonValue]] | None:
        raise AssertionError("not used")

    async def version_resources(
        self, agent_version_id: UUID
    ) -> tuple[UUID, dict[str, JsonValue]] | None:
        return agent_version_id, _RESOURCES

    async def assign(
        self,
        context: TaskAssignmentContext,
        request: ResourceRequest,
        agent_version_id: UUID,
        project_limit: int,
    ) -> Assignment:
        raise AssertionError("not used")

    async def release(self, instance_id: UUID) -> None:
        raise AssertionError("not used")

    async def retire(self, instance_id: UUID) -> None:
        raise AssertionError("not used")

    async def worker_spec_source(
        self, instance_id: UUID, context: TaskAssignmentContext
    ) -> WorkerSpecSource:
        raise AssertionError("not used")


@pytest.mark.asyncio
async def test_matching_uses_capabilities_not_role_and_reports_gaps() -> None:
    repository = _CapabilityRepository(
        [
            candidate(_VERSION_A, ("react", "typescript"), role="frontend-developer"),
            candidate(_VERSION_B, ("python",), role="backend-developer"),
        ]
    )
    manager = MultiAgentManager(package_catalog=_Catalog(), repository=repository)
    tasks = (
        TaskRequirement(
            task_id=UUID("01890000-0000-7000-8000-000000000406"),
            required_capabilities=("react",),
            role="something-else",
        ),
        TaskRequirement(
            task_id=UUID("01890000-0000-7000-8000-000000000407"),
            required_capabilities=("react", "kubernetes"),
            role="frontend-developer",
        ),
    )

    proposal = await manager.propose_task_roster(tasks)

    assert proposal.entries[0].agent_version_id == _VERSION_A
    assert proposal.entries[0].uncovered_capabilities == ()
    assert proposal.entries[1].agent_version_id == _VERSION_A
    assert proposal.entries[1].uncovered_capabilities == ("kubernetes",)
    assert proposal.gaps == ("kubernetes",)
    assert proposal.entries[0].permissions == {"filesystem": {"read": ["workspace"]}}


@pytest.mark.asyncio
async def test_v1alpha1_role_matches_as_its_only_capability() -> None:
    repository = _CapabilityRepository(
        [candidate(_VERSION_A, ("frontend-developer",), role="frontend-developer")]
    )
    manager = MultiAgentManager(package_catalog=_Catalog(), repository=repository)
    proposal = await manager.propose_task_roster(
        (
            TaskRequirement(
                task_id=UUID("01890000-0000-7000-8000-000000000408"),
                required_capabilities=("frontend-developer",),
            ),
        )
    )
    assert proposal.entries[0].agent_version_id == _VERSION_A
    assert proposal.gaps == ()


@pytest.mark.asyncio
async def test_recruit_task_roster_caps_instances_by_concurrency_and_version() -> None:
    repository = _CapabilityRepository([])
    manager = MultiAgentManager(package_catalog=_Catalog(), repository=repository)
    roster = ApprovedTaskRoster(
        entries=(
            TaskRosterEntry(task_id=UUID(int=1), agent_version_id=_VERSION_A),
            TaskRosterEntry(task_id=UUID(int=2), agent_version_id=_VERSION_A),
            TaskRosterEntry(task_id=UUID(int=3), agent_version_id=_VERSION_A),
            TaskRosterEntry(task_id=UUID(int=4), agent_version_id=_VERSION_B),
        ),
        project_max_concurrency=2,
    )
    project_id = UUID("01890000-0000-7000-8000-000000000409")

    instances = await manager.recruit_task_roster(project_id, roster)

    assert repository.recruited == [(project_id, ((_VERSION_A, 2), (_VERSION_B, 1)))]
    assert len(instances) == 3


@pytest.mark.asyncio
async def test_worker_spec_runs_v1alpha2_package_without_default_workflow() -> None:
    package = validate_package(
        _REPO_ROOT / "agent_templates" / "frontend-developer-v1alpha2", "0.1.0"
    )
    assert package.agent.get("workflows") in (None, {"default": None})
    definition = AgentDefinition(
        slug="frontend-developer-v1alpha2",
        display_name="Frontend Developer",
        role="frontend-developer",
        version="0.1.0",
        instructions=package.instructions_body,
        definition=package.agent,
        permissions=package.permissions,
        capabilities=("frontend", "react", "typescript", "accessibility"),
    )
    repository = _CapabilityRepository([])
    repository.worker_spec_source = (  # type: ignore[method-assign]
        lambda instance_id, context: _source(definition)
    )
    manager = MultiAgentManager(
        package_catalog=_Catalog(package),
        repository=repository,
        task_context_provider=_TaskContexts(),
    )

    spec = await manager.worker_spec(UUID(int=10), _TASK_ID)

    assert spec.model == "default"
    assert "## Workflow:" not in spec.system_prompt
    assert "## Task\nTitle: Build button" in spec.system_prompt


_TASK_ID = UUID("01890000-0000-7000-8000-000000000410")


async def _source(definition: AgentDefinition) -> WorkerSpecSource:
    return WorkerSpecSource(
        agent_version_id=_VERSION_A,
        definition=definition,
        source=VersionSource(
            source="builtin",
            package_installation_id=_INSTALLATION_ID,
            source_ref="agent_templates/frontend-developer-v1alpha2",
        ),
    )


class _TaskContexts:
    async def get_task_context(self, task_id: UUID) -> TaskAssignmentContext:
        return TaskAssignmentContext(
            project_id=UUID("01890000-0000-7000-8000-000000000411"),
            task_id=task_id,
            role="frontend-developer",
            title="Build button",
            acceptance_criteria=("Keyboard accessible",),
            write_paths=("src/button.tsx",),
            required_capabilities=("frontend", "react"),
        )
