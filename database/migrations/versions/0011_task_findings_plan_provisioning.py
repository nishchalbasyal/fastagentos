"""task review findings and plan provisioning times

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The previous attempt's findings, shown to the Specialist when the Task is re-dispatched.
    op.add_column(
        "tasks",
        sa.Column(
            "review_findings",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    # When each post-approval step finished; NULL means tick() still has to run it.
    op.add_column(
        "project_plans",
        sa.Column("workforce_recruited_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "project_plans",
        sa.Column("repository_prepared_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("project_plans", "repository_prepared_at")
    op.drop_column("project_plans", "workforce_recruited_at")
    op.drop_column("tasks", "review_findings")
