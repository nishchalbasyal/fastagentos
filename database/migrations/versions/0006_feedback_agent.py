"""evaluations and human feedback

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # evaluations.task_id gets its foreign key to tasks in M2.6 (ADR 0013).
    op.create_table(
        "evaluations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("agent_version_id", sa.Uuid(), nullable=False),
        sa.Column("attempt", sa.SmallInteger(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column(
            "flags", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("evaluated_commit", sa.CHAR(length=40), nullable=False),
        sa.Column(
            "check_results",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "scope_report",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "findings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "session_ids",
            postgresql.ARRAY(sa.Uuid()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("attempt >= 1", name="ck_evaluations_attempt"),
        sa.CheckConstraint(
            "verdict IN ('pass', 'needs_changes', 'fail', 'error')",
            name="ck_evaluations_verdict",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_evaluations_workspace_id_workspaces",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["agent_versions.id"],
            name="fk_evaluations_agent_version_id_agent_versions",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_evaluations"),
        sa.UniqueConstraint("task_id", "attempt", name="uq_evaluations_task_id"),
    )
    op.create_index(
        "ix_evaluations_agent_version_id_created_at",
        "evaluations",
        ["agent_version_id", "created_at"],
    )
    op.create_table(
        "human_feedback",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "target_type IN ('task', 'evaluation', 'session', 'agent_version')",
            name="ck_human_feedback_target_type",
        ),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_human_feedback_rating"),
        sa.CheckConstraint(
            "rating IS NOT NULL OR comment IS NOT NULL",
            name="ck_human_feedback_rating_or_comment",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_human_feedback"),
    )
    op.create_index(
        "ix_human_feedback_target_type_target_id",
        "human_feedback",
        ["target_type", "target_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_human_feedback_target_type_target_id", table_name="human_feedback")
    op.drop_table("human_feedback")
    op.drop_index("ix_evaluations_agent_version_id_created_at", table_name="evaluations")
    op.drop_table("evaluations")
