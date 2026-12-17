"""agent version capabilities for capability-based recruitment

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_versions",
        sa.Column(
            "capabilities",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    # v1alpha1 versions used their role as their only capability (ADR 0016). The immutability
    # trigger from 0003 is paused only for this migration's backfill and re-enabled below.
    op.execute("ALTER TABLE agent_versions DISABLE TRIGGER agent_versions_immutable")
    op.execute(
        "UPDATE agent_versions SET capabilities = ARRAY[agents.role] "
        "FROM agents WHERE agents.id = agent_versions.agent_id"
    )
    op.execute("ALTER TABLE agent_versions ENABLE TRIGGER agent_versions_immutable")


def downgrade() -> None:
    op.drop_column("agent_versions", "capabilities")
