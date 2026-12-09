"""Add prepared run state and recoverable generation publication."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_resumable_runs"
down_revision: str | None = "0002_turn_fingerprint_task_lease"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ai_turns", sa.Column("prepared_context", sa.JSON(), nullable=True))
    op.add_column(
        "ai_turns", sa.Column("worker_id", sa.String(length=100), nullable=True)
    )
    op.add_column(
        "ai_turns", sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "ai_turns",
        sa.Column(
            "cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "ai_turns", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "ai_turns", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "ai_run_outbox",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("run_id", sa.String(length=36), nullable=False, unique=True),
        sa.Column("published", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["ai_turns.id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("ai_run_outbox")
    op.drop_column("ai_turns", "completed_at")
    op.drop_column("ai_turns", "started_at")
    op.drop_column("ai_turns", "cancel_requested")
    op.drop_column("ai_turns", "lease_until")
    op.drop_column("ai_turns", "worker_id")
    op.drop_column("ai_turns", "prepared_context")
