"""neutral runtime contract: provider and runtime ids, runtime session and resume refs

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-17

ADR 0014: Sessions name the Model provider and Agent runtime that ran them, and keep the
runtime's own references under neutral names. Before this revision only the Claude Agent
SDK ran Sessions, so existing rows are backfilled as provider `anthropic`, runtime
`claude-agent-sdk`. Renames keep every stored value; the downgrade restores the old names.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("sessions", "sdk_session_id", new_column_name="runtime_session_ref")
    op.alter_column("checkpoints", "sdk_session_id", new_column_name="runtime_session_ref")
    op.add_column("sessions", sa.Column("provider", sa.Text(), nullable=True))
    op.add_column("sessions", sa.Column("runtime", sa.Text(), nullable=True))
    op.add_column("sessions", sa.Column("resume_ref", sa.Text(), nullable=True))
    op.execute("UPDATE sessions SET provider = 'anthropic', runtime = 'claude-agent-sdk'")
    op.alter_column("sessions", "provider", nullable=False)
    op.alter_column("sessions", "runtime", nullable=False)


def downgrade() -> None:
    op.drop_column("sessions", "resume_ref")
    op.drop_column("sessions", "runtime")
    op.drop_column("sessions", "provider")
    op.alter_column("checkpoints", "runtime_session_ref", new_column_name="sdk_session_id")
    op.alter_column("sessions", "runtime_session_ref", new_column_name="sdk_session_id")
