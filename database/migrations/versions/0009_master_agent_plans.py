"""master agent plans, milestones, tasks and task dependencies

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "project_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'proposed'"), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("plan", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("roster", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("budget_estimate_usd", sa.Numeric(12, 6), nullable=False),
        sa.Column(
            "flagged_capabilities",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("created_by_session_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('proposed', 'approved', 'rejected', 'superseded')",
            name="ck_project_plans_status",
        ),
        sa.CheckConstraint(
            "budget_estimate_usd >= 0", name="ck_project_plans_budget_estimate_non_negative"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_session_id"],
            ["sessions.id"],
            name="fk_project_plans_created_by_session_id_sessions",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_project_plans_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_project_plans"),
        sa.UniqueConstraint("project_id", "version", name="uq_project_plans_project_version"),
    )
    op.create_index(
        "ix_project_plans_project_id_approved",
        "project_plans",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("status = 'approved'"),
    )

    op.create_table(
        "milestones",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.SmallInteger(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.CheckConstraint("ordinal >= 1", name="ck_milestones_ordinal"),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["project_plans.id"],
            name="fk_milestones_plan_id_project_plans",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_milestones"),
        sa.UniqueConstraint("plan_id", "ordinal", name="uq_milestones_plan_id_ordinal"),
    )

    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("milestone_id", sa.Uuid(), nullable=True),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column(
            "required_capabilities",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("suggested_workflow", sa.Text(), nullable=True),
        sa.Column("reviewer_capability", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("blocked_reason", sa.Text(), nullable=True),
        sa.Column("priority", sa.SmallInteger(), server_default=sa.text("50"), nullable=False),
        sa.Column("acceptance_criteria", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("write_paths", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column(
            "resource_request",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "estimated_cost_usd",
            sa.Numeric(12, 6),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("review_cycles", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "max_review_cycles", sa.SmallInteger(), server_default=sa.text("3"), nullable=False
        ),
        sa.Column("conflict_count", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("attempt", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("agent_instance_id", sa.Uuid(), nullable=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'ready', 'running', 'in_review', 'needs_changes', "
            "'awaiting_approval', 'blocked', 'done', 'failed', 'cancelled')",
            name="ck_tasks_status",
        ),
        sa.CheckConstraint("priority BETWEEN 0 AND 100", name="ck_tasks_priority"),
        sa.CheckConstraint(
            "jsonb_array_length(acceptance_criteria) > 0",
            name="ck_tasks_acceptance_criteria_non_empty",
        ),
        sa.CheckConstraint("review_cycles >= 0", name="ck_tasks_review_cycles_non_negative"),
        sa.CheckConstraint(
            "max_review_cycles >= 0", name="ck_tasks_max_review_cycles_non_negative"
        ),
        sa.CheckConstraint("conflict_count >= 0", name="ck_tasks_conflict_count_non_negative"),
        sa.CheckConstraint("attempt >= 0", name="ck_tasks_attempt_non_negative"),
        sa.CheckConstraint("estimated_cost_usd >= 0", name="ck_tasks_estimated_cost_non_negative"),
        sa.CheckConstraint(
            "status <> 'blocked' OR blocked_reason IS NOT NULL",
            name="ck_tasks_blocked_reason_required",
        ),
        sa.ForeignKeyConstraint(
            ["agent_instance_id"],
            ["agent_instances.id"],
            name="fk_tasks_agent_instance_id_agent_instances",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["milestone_id"],
            ["milestones.id"],
            name="fk_tasks_milestone_id_milestones",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["project_plans.id"],
            name="fk_tasks_plan_id_project_plans",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_tasks_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["sessions.id"],
            name="fk_tasks_session_id_sessions",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_tasks_workspace_id_workspaces",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tasks"),
        sa.UniqueConstraint("project_id", "key", name="uq_tasks_project_key"),
    )
    op.create_index(
        "ix_tasks_project_status_priority_ready_at",
        "tasks",
        ["project_id", "status", sa.text("priority DESC"), "ready_at"],
    )
    op.create_index(
        "ix_tasks_needs_you",
        "tasks",
        ["project_id"],
        postgresql_where=sa.text("status IN ('blocked', 'awaiting_approval')"),
    )
    op.create_index(
        "ix_tasks_agent_instance_id",
        "tasks",
        ["agent_instance_id"],
        postgresql_where=sa.text("agent_instance_id IS NOT NULL"),
    )

    op.create_table(
        "task_dependencies",
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("depends_on_task_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("task_id <> depends_on_task_id", name="ck_task_dependencies_not_self"),
        sa.ForeignKeyConstraint(
            ["depends_on_task_id"],
            ["tasks.id"],
            name="fk_task_dependencies_depends_on_task_id_tasks",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name="fk_task_dependencies_task_id_tasks",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("task_id", "depends_on_task_id", name="pk_task_dependencies"),
    )
    op.create_index(
        "ix_task_dependencies_depends_on_task_id",
        "task_dependencies",
        ["depends_on_task_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_task_dependencies_depends_on_task_id", table_name="task_dependencies")
    op.drop_table("task_dependencies")
    op.drop_index("ix_tasks_agent_instance_id", table_name="tasks")
    op.drop_index("ix_tasks_needs_you", table_name="tasks")
    op.drop_index("ix_tasks_project_status_priority_ready_at", table_name="tasks")
    op.drop_table("tasks")
    op.drop_table("milestones")
    op.drop_index("ix_project_plans_project_id_approved", table_name="project_plans")
    op.drop_table("project_plans")
