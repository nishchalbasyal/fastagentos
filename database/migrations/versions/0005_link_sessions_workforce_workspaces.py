"""Link the M2.2-M2.4 tables: sessions to agent_instances and workspaces.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16

ADR 0013 deferred these references until all three milestones were merged. Adding a
foreign key validates existing rows, so this upgrade fails if a stored id has no match.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_foreign_key(
        "fk_sessions_agent_instance_id_agent_instances",
        "sessions",
        "agent_instances",
        ["agent_instance_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_sessions_workspace_id_workspaces",
        "sessions",
        "workspaces",
        ["workspace_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_sessions_workspace_id_workspaces", "sessions", type_="foreignkey")
    op.drop_constraint(
        "fk_sessions_agent_instance_id_agent_instances", "sessions", type_="foreignkey"
    )
