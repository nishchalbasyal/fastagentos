"""Public contracts for the MultiAgent Manager."""

from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, Field, JsonValue


class AgentDefinition(BaseModel, frozen=True):
    slug: str
    display_name: str
    role: str
    version: str
    instructions: str
    definition: dict[str, JsonValue]
    permissions: dict[str, JsonValue]
    description: str | None = None
    skills: tuple[dict[str, JsonValue], ...] = ()
    capabilities: tuple[str, ...] = ()


class VersionSource(BaseModel, frozen=True):
    source: Literal["builtin", "improvement", "package", "manual"]
    package_installation_id: UUID | None = None
    source_ref: str | None = None


class RoleRequirement(BaseModel, frozen=True):
    role: str
    task_count: int = Field(ge=0)


class RosterProposal(BaseModel, frozen=True):
    versions_by_role: dict[str, UUID]
    gaps: tuple[str, ...] = ()


class TaskRequirement(BaseModel, frozen=True):
    """Capabilities one Task needs, and any Specialists the user has already rejected."""

    task_id: UUID
    required_capabilities: tuple[str, ...] = Field(min_length=1)
    role: str | None = None
    excluded_agent_version_ids: tuple[UUID, ...] = ()


class RosterCandidate(BaseModel, frozen=True):
    """An installed, enabled Agent version considered for capability-based recruitment."""

    agent_version_id: UUID
    role: str
    capabilities: tuple[str, ...] = ()
    model_tier: Literal["fast", "default", "deep"] = "default"
    created_at: datetime
    permissions: dict[str, JsonValue] = Field(default_factory=dict)
    evaluation_passes: int = 0
    evaluation_other: int = 0
    display_name: str | None = None


class TaskRosterEntry(BaseModel, frozen=True):
    """The Specialist chosen for one Task, or the capabilities it leaves uncovered."""

    task_id: UUID
    agent_version_id: UUID | None = None
    role: str | None = None
    capabilities: tuple[str, ...] = ()
    uncovered_capabilities: tuple[str, ...] = ()
    permissions: dict[str, JsonValue] = Field(default_factory=dict)


class TaskRosterProposal(BaseModel, frozen=True):
    entries: tuple[TaskRosterEntry, ...]
    gaps: tuple[str, ...] = ()


class ApprovedTaskRoster(BaseModel, frozen=True):
    entries: tuple[TaskRosterEntry, ...]
    project_max_concurrency: int | None = Field(default=3, gt=0)


class RosterVersion(BaseModel, frozen=True):
    role: str
    agent_version_id: UUID
    created_at: datetime


class RecruitmentRequest(BaseModel, frozen=True):
    role: str
    agent_version_id: UUID
    count: int = Field(gt=0)


class ApprovedRoster(BaseModel, frozen=True):
    versions_by_role: dict[str, UUID]
    tasks_by_role: dict[str, int]
    project_max_concurrency: int | None = Field(default=3, gt=0)


class TaskAssignmentContext(BaseModel, frozen=True):
    project_id: UUID
    task_id: UUID
    role: str
    project_max_concurrency: int | None = Field(default=3, gt=0)
    title: str = ""
    acceptance_criteria: tuple[str, ...] = ()
    write_paths: tuple[str, ...] = ()
    task_resources: dict[str, JsonValue] = Field(default_factory=dict)
    required_capabilities: tuple[str, ...] = ()
    suggested_workflow: str | None = None
    approved_agent_version_id: UUID | None = None


class Assignment(BaseModel, frozen=True):
    task_id: UUID
    agent_instance_id: UUID | None = None
    decision: Literal["launch", "queue", "reduce", "reject"]
    allocation_id: UUID | None = None
    reason: str


class WorkerSpec(BaseModel, frozen=True):
    agent_version_id: UUID
    system_prompt: str
    skills: tuple[str, ...]
    model: Literal["fast", "default", "deep"]
    tools_requested: tuple[str, ...]
    permissions_declared: dict[str, JsonValue]
    default_resources: dict[str, JsonValue]


class WorkerSpecSource(BaseModel, frozen=True):
    agent_version_id: UUID
    definition: AgentDefinition
    source: VersionSource


class AgentInstanceRef(BaseModel, frozen=True):
    id: UUID
    project_id: UUID
    agent_version_id: UUID
    display_name: str
    role: str
    status: Literal["idle", "working", "suspended", "retired"]


class WorkforceView(BaseModel, frozen=True):
    project_id: UUID
    instances: tuple[AgentInstanceRef, ...]


class ResourceRequest(BaseModel, frozen=True):
    kind: Literal["worker", "feedback_check", "feedback_review", "host_session"]
    cpu: float = Field(gt=0)
    memory_mb: int = Field(gt=0)
    disk_mb: int = Field(gt=0)
    gpu: Literal["none", "optional", "required"] = "none"
    timeout_s: int = Field(gt=0)
    priority: int = Field(default=50, ge=0, le=100)
    project_id: UUID
    task_id: UUID | None = None


class AdmissionDecision(BaseModel, frozen=True):
    decision: Literal["launch", "queue", "reduce", "reject"]
    reason: str
    allocation_id: None = None


class TaskContextProvider(Protocol):
    async def get_task_context(self, task_id: UUID) -> TaskAssignmentContext: ...


class ResourceAdmission(Protocol):
    async def request_admission(self, request: ResourceRequest) -> AdmissionDecision: ...


class MultiAgentManager(Protocol):
    async def propose_roster(self, plan: tuple[RoleRequirement, ...]) -> RosterProposal: ...

    async def propose_task_roster(
        self, plan: tuple[TaskRequirement, ...]
    ) -> TaskRosterProposal: ...

    async def recruit(self, project_id: UUID, roster: ApprovedRoster) -> list[AgentInstanceRef]: ...

    async def recruit_task_roster(
        self, project_id: UUID, roster: ApprovedTaskRoster
    ) -> list[AgentInstanceRef]: ...

    async def assign(self, task_id: UUID) -> Assignment: ...

    async def worker_spec(self, instance_id: UUID, task_id: UUID) -> WorkerSpec: ...

    async def release(self, instance_id: UUID) -> None: ...

    async def retire(self, instance_id: UUID) -> None: ...

    async def register_version(
        self, definition: AgentDefinition, source: VersionSource
    ) -> UUID: ...

    async def workforce_view(self, project_id: UUID) -> WorkforceView: ...
