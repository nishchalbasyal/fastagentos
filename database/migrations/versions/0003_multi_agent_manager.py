"""MultiAgent Manager and package installations.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_IMMUTABLE_FUNCTION = """
CREATE FUNCTION agentos_agent_versions_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (to_jsonb(NEW) - 'status') IS DISTINCT FROM (to_jsonb(OLD) - 'status') THEN
    RAISE EXCEPTION 'agent_versions rows are immutable except status updates'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$
"""


def upgrade() -> None:
    op.create_table(
        "agents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("origin IN ('builtin', 'local', 'installed')", name="origin"),
        sa.PrimaryKeyConstraint("id", name="pk_agents"),
        sa.UniqueConstraint("slug", name="uq_agents_slug"),
    )
    op.create_index(
        "ix_agents_role_enabled",
        "agents",
        ["role"],
        postgresql_where=sa.text("enabled"),
    )

    op.create_table(
        "package_installations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("package_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=True),
        sa.Column("digest_sha256", sa.CHAR(64), nullable=False),
        sa.Column("hub_verification", sa.Text(), nullable=True),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("installed_path", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'installed'"), nullable=False),
        sa.Column(
            "installed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("source IN ('builtin', 'file', 'hub')", name="source"),
        sa.CheckConstraint(
            "status IN ('installed', 'superseded', 'rolled_back', 'uninstalled')",
            name="status",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_package_installations"),
        sa.UniqueConstraint(
            "package_id",
            "version",
            "digest_sha256",
            name="uq_package_installations_package_version_digest",
        ),
    )
    op.create_index(
        "ix_package_installations_package_installed_at",
        "package_installations",
        ["package_id", sa.text("installed_at DESC")],
    )

    op.create_table(
        "agent_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("parent_version_id", sa.Uuid(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("definition", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("permissions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content_sha256", sa.CHAR(64), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("package_installation_id", sa.Uuid(), nullable=True),
        sa.Column("changelog", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source IN ('builtin', 'improvement', 'package', 'manual')", name="source"
        ),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="status"),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name="fk_agent_versions_agent_id_agents",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parent_version_id"],
            ["agent_versions.id"],
            name="fk_agent_versions_parent_version_id_agent_versions",
        ),
        sa.ForeignKeyConstraint(
            ["package_installation_id"],
            ["package_installations.id"],
            name="fk_agent_versions_package_installation_id_package_installations",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_versions"),
        sa.UniqueConstraint("agent_id", "version", name="uq_agent_versions_agent_version"),
    )
    op.create_index(
        "ix_agent_versions_agent_created_at",
        "agent_versions",
        ["agent_id", sa.text("created_at DESC")],
    )
    op.execute(_IMMUTABLE_FUNCTION)
    op.execute(
        "CREATE TRIGGER agent_versions_immutable BEFORE UPDATE ON agent_versions "
        "FOR EACH ROW EXECUTE FUNCTION agentos_agent_versions_immutable()"
    )

    op.create_table(
        "agent_skills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agent_version_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.CHAR(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["agent_versions.id"],
            name="fk_agent_skills_agent_version_id_agent_versions",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_skills"),
        sa.UniqueConstraint("agent_version_id", "name", name="uq_agent_skills_version_name"),
    )

    op.create_table(
        "agent_instances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("agent_version_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'provisioning'"), nullable=False),
        sa.Column("budget_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("spent_usd", sa.Numeric(12, 6), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "consecutive_failures", sa.SmallInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("unavailable_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('provisioning', 'idle', 'working', 'suspended', 'retired')",
            name="status",
        ),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["agent_versions.id"],
            name="fk_agent_instances_agent_version_id_agent_versions",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_agent_instances_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_instances"),
    )
    op.create_index(
        "ix_agent_instances_project_status", "agent_instances", ["project_id", "status"]
    )


def downgrade() -> None:
    op.drop_index("ix_agent_instances_project_status", table_name="agent_instances")
    op.drop_table("agent_instances")
    op.drop_table("agent_skills")
    op.execute("DROP TRIGGER agent_versions_immutable ON agent_versions")
    op.execute("DROP FUNCTION agentos_agent_versions_immutable()")
    op.drop_index("ix_agent_versions_agent_created_at", table_name="agent_versions")
    op.drop_table("agent_versions")
    op.drop_index(
        "ix_package_installations_package_installed_at", table_name="package_installations"
    )
    op.drop_table("package_installations")
    op.drop_index("ix_agents_role_enabled", table_name="agents")
    op.drop_table("agents")
