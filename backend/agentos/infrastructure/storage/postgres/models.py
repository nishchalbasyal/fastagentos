"""PostgreSQL persistence models for the foundation schema."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import Uuid

from agentos.core.ids import new_id


class Base(DeclarativeBase):
    """Base metadata with stable database constraint names."""

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class ProjectRow(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'discovery', 'planning', 'awaiting_plan_approval', "
            "'executing', 'paused', 'reviewing', 'completed', 'cancelled', 'failed')",
            name="status",
        ),
        CheckConstraint("budget_usd > 0", name="budget_usd_positive"),
        UniqueConstraint("slug", name="uq_projects_slug"),
        Index("ix_projects_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    repo_path: Mapped[str] = mapped_column(Text, nullable=False)
    base_branch: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'draft'"))
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    spent_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0")
    )
    max_concurrency: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class EventRow(Base):
    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_project_id_id", "project_id", "id"),
        Index("ix_events_type_id", "type", "id"),
        Index(
            "ix_events_session_id_id",
            "session_id",
            "id",
            postgresql_where=text("session_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE")
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    agent_instance_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UserSettingRow(Base):
    __tablename__ = "user_settings"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


# --- M2.2 Session Manager ---
# References to tables a later milestone owns (tasks, execution_grants, resource_allocations)
# are plain nullable uuids until that milestone adds the foreign key; agent_instances and
# workspaces were linked by revision 0005: docs/decisions/0013-deferred-foreign-keys.md.


class SessionRow(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint(
            "role IN ('master', 'feedback_review', 'feedback_check', 'worker')", name="role"
        ),
        CheckConstraint(
            "status IN ('starting', 'active', 'interrupted', 'completed', 'failed', "
            "'timed_out', 'budget_exhausted', 'abandoned')",
            name="status",
        ),
        CheckConstraint(
            "role <> 'worker' OR agent_instance_id IS NOT NULL",
            name="worker_has_agent_instance",
        ),
        Index(
            "ix_sessions_status",
            "status",
            postgresql_where=text("status IN ('starting', 'active', 'interrupted')"),
        ),
        Index("ix_sessions_task_id_created_at", "task_id", "created_at"),
        Index("ix_sessions_project_id_created_at", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    agent_instance_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agent_instances.id", ondelete="SET NULL")
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    # ADR 0014: the Model provider and Agent runtime that ran the Session, and the runtime's
    # own opaque references (its session id, and the reference this Session resumed from).
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    runtime: Mapped[str] = mapped_column(Text, nullable=False)
    runtime_session_ref: Mapped[str | None] = mapped_column(Text)
    resume_ref: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    max_turns: Mapped[int] = mapped_column(Integer, nullable=False)
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    spent_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0")
    )
    turns: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    input_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    cache_read_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    cache_write_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    grant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    allocation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL")
    )
    recovery_count: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    # A fixed reason code plus an exception class name; never an error message (no secrets).
    failure_reason: Mapped[str | None] = mapped_column(Text)
    structured_output: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CheckpointRow(Base):
    __tablename__ = "checkpoints"
    __table_args__ = (
        CheckConstraint(
            "reason IN ('pre_compact', 'progress', 'interval', 'suspend', 'completion', 'manual')",
            name="reason",
        ),
        UniqueConstraint("session_id", "seq", name="uq_checkpoints_session_id_seq"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    runtime_session_ref: Mapped[str | None] = mapped_column(Text)
    # Relative to the Session's own directory.
    transcript_ref: Mapped[str | None] = mapped_column(Text)
    snapshot_commit: Mapped[str | None] = mapped_column(CHAR(40))
    # {steps_done[], next_step, notes}: fixed codes and class names only, never secrets.
    progress: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    turns: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# --- M2.3 MultiAgent Manager ---


class AgentRow(Base):
    __tablename__ = "agents"
    __table_args__ = (
        CheckConstraint("origin IN ('builtin', 'local', 'installed')", name="origin"),
        UniqueConstraint("slug", name="uq_agents_slug"),
        Index(
            "ix_agents_role_enabled",
            "role",
            postgresql_where=text("enabled"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PackageInstallationRow(Base):
    __tablename__ = "package_installations"
    __table_args__ = (
        CheckConstraint("source IN ('builtin', 'file', 'hub')", name="source"),
        CheckConstraint(
            "status IN ('installed', 'superseded', 'rolled_back', 'uninstalled')",
            name="status",
        ),
        UniqueConstraint(
            "package_id",
            "version",
            "digest_sha256",
            name="uq_package_installations_package_version_digest",
        ),
        Index(
            "ix_package_installations_package_installed_at",
            "package_id",
            desc("installed_at"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    package_id: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[str | None] = mapped_column(Text)
    digest_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    hub_verification: Mapped[str | None] = mapped_column(Text)
    manifest: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    installed_path: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'installed'"))
    installed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentVersionRow(Base):
    __tablename__ = "agent_versions"
    __table_args__ = (
        CheckConstraint("source IN ('builtin', 'improvement', 'package', 'manual')", name="source"),
        CheckConstraint("status IN ('active', 'disabled')", name="status"),
        UniqueConstraint("agent_id", "version", name="uq_agent_versions_agent_version"),
        Index(
            "ix_agent_versions_agent_created_at",
            "agent_id",
            desc("created_at"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    agent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[str] = mapped_column(Text, nullable=False)
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agent_versions.id")
    )
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    definition: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    permissions: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    capabilities: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    package_installation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("package_installations.id", ondelete="SET NULL"),
    )
    changelog: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AgentSkillRow(Base):
    __tablename__ = "agent_skills"
    __table_args__ = (
        UniqueConstraint(
            "agent_version_id",
            "name",
            name="uq_agent_skills_version_name",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    agent_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agent_versions.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)


class AgentInstanceRow(Base):
    __tablename__ = "agent_instances"
    __table_args__ = (
        CheckConstraint(
            "status IN ('provisioning', 'idle', 'working', 'suspended', 'retired')",
            name="status",
        ),
        Index("ix_agent_instances_project_status", "project_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    agent_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agent_versions.id", ondelete="RESTRICT"), nullable=False
    )
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'provisioning'"))
    budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    spent_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0")
    )
    consecutive_failures: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    unavailable_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


# --- M2.4 Repo Manager ---
class RepositoryRow(Base):
    __tablename__ = "repositories"
    __table_args__ = (
        CheckConstraint(
            "status IN ('inspected', 'prepared', 'delivered', 'archived')",
            name="status",
        ),
        UniqueConstraint("project_id", name="uq_repositories_project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    path: Mapped[str] = mapped_column(Text, nullable=False)
    base_branch: Mapped[str] = mapped_column(Text, nullable=False)
    base_commit: Mapped[str] = mapped_column(CHAR(40), nullable=False)
    integration_branch: Mapped[str | None] = mapped_column(Text)
    inspection: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class WorkspaceRow(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'integrated', 'conflicted', 'removed')",
            name="status",
        ),
        UniqueConstraint("path", name="uq_workspaces_path"),
        Index(
            "ix_workspaces_repository_id_active",
            "repository_id",
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_workspaces_task_id", "task_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    path: Mapped[str] = mapped_column(Text, nullable=False)
    branch: Mapped[str] = mapped_column(Text, nullable=False)
    base_commit: Mapped[str] = mapped_column(CHAR(40), nullable=False)
    head_commit: Mapped[str | None] = mapped_column(CHAR(40))
    write_paths: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    integrated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- M2.5 Feedback Agent ---
class EvaluationRow(Base):
    __tablename__ = "evaluations"
    __table_args__ = (
        CheckConstraint("attempt >= 1", name="attempt"),
        CheckConstraint("verdict IN ('pass', 'needs_changes', 'fail', 'error')", name="verdict"),
        UniqueConstraint("task_id", "attempt", name="uq_evaluations_task_id"),
        Index("ix_evaluations_agent_version_id_created_at", "agent_version_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    # No foreign key to tasks until M2.6 (ADR 0013).
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL")
    )
    agent_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agent_versions.id", ondelete="RESTRICT"), nullable=False
    )
    attempt: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    verdict: Mapped[str] = mapped_column(Text, nullable=False)
    flags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    evaluated_commit: Mapped[str] = mapped_column(CHAR(40), nullable=False)
    check_results: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    scope_report: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    findings: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    session_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid(as_uuid=True)), nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class HumanFeedbackRow(Base):
    __tablename__ = "human_feedback"
    __table_args__ = (
        CheckConstraint(
            "target_type IN ('task', 'evaluation', 'session', 'agent_version')",
            name="target_type",
        ),
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating"),
        CheckConstraint("rating IS NOT NULL OR comment IS NOT NULL", name="rating_or_comment"),
        Index("ix_human_feedback_target_type_target_id", "target_type", "target_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    target_type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# --- M2.6 Master Agent ---


class DiscoveryQuestionRow(Base):
    __tablename__ = "discovery_questions"
    __table_args__ = (
        CheckConstraint("ordinal >= 1", name="ordinal"),
        CheckConstraint("answer IS NULL OR skipped_at IS NULL", name="answer_or_skip"),
        CheckConstraint("(answer IS NULL) = (answered_at IS NULL)", name="answered_at"),
        UniqueConstraint("project_id", "ordinal", name="uq_discovery_questions_project_id_ordinal"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    skipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ProjectPlanRow(Base):
    __tablename__ = "project_plans"
    __table_args__ = (
        CheckConstraint(
            "status IN ('proposed', 'approved', 'rejected', 'superseded')", name="status"
        ),
        CheckConstraint("budget_estimate_usd >= 0", name="budget_estimate_non_negative"),
        UniqueConstraint("project_id", "version", name="uq_project_plans_project_version"),
        Index(
            "ix_project_plans_project_id_approved",
            "project_id",
            unique=True,
            postgresql_where=text("status = 'approved'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'proposed'"))
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    plan: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    roster: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    budget_estimate_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    flagged_capabilities: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    created_by_session_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sessions.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    workforce_recruited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    repository_prepared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MilestoneRow(Base):
    __tablename__ = "milestones"
    __table_args__ = (
        CheckConstraint("ordinal >= 1", name="ordinal"),
        UniqueConstraint("plan_id", "ordinal", name="uq_milestones_plan_id_ordinal"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("project_plans.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class TaskRow(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'ready', 'running', 'in_review', 'needs_changes', "
            "'awaiting_approval', 'blocked', 'done', 'failed', 'cancelled')",
            name="status",
        ),
        CheckConstraint("priority BETWEEN 0 AND 100", name="priority"),
        CheckConstraint(
            "jsonb_array_length(acceptance_criteria) > 0", name="acceptance_criteria_non_empty"
        ),
        CheckConstraint("review_cycles >= 0", name="review_cycles_non_negative"),
        CheckConstraint("max_review_cycles >= 0", name="max_review_cycles_non_negative"),
        CheckConstraint("conflict_count >= 0", name="conflict_count_non_negative"),
        CheckConstraint("attempt >= 0", name="attempt_non_negative"),
        CheckConstraint("estimated_cost_usd >= 0", name="estimated_cost_non_negative"),
        CheckConstraint(
            "status <> 'blocked' OR blocked_reason IS NOT NULL", name="blocked_reason_required"
        ),
        UniqueConstraint("project_id", "key", name="uq_tasks_project_key"),
        Index(
            "ix_tasks_project_status_priority_ready_at",
            "project_id",
            "status",
            desc("priority"),
            "ready_at",
        ),
        Index(
            "ix_tasks_needs_you",
            "project_id",
            postgresql_where=text("status IN ('blocked', 'awaiting_approval')"),
        ),
        Index(
            "ix_tasks_agent_instance_id",
            "agent_instance_id",
            postgresql_where=text("agent_instance_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("project_plans.id", ondelete="RESTRICT"), nullable=False
    )
    milestone_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("milestones.id", ondelete="SET NULL")
    )
    key: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    required_capabilities: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    suggested_workflow: Mapped[str | None] = mapped_column(Text)
    reviewer_capability: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("50"))
    acceptance_criteria: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    write_paths: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    resource_request: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0")
    )
    review_cycles: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    max_review_cycles: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("3")
    )
    conflict_count: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    attempt: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    agent_instance_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agent_instances.id", ondelete="SET NULL")
    )
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL")
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sessions.id", ondelete="SET NULL")
    )
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_findings: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TaskDependencyRow(Base):
    __tablename__ = "task_dependencies"
    __table_args__ = (
        CheckConstraint("task_id <> depends_on_task_id", name="not_self"),
        Index("ix_task_dependencies_depends_on_task_id", "depends_on_task_id"),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    depends_on_task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
