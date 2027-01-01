"""Make legacy experimental ai_conversations.condition column nullable (Phase 01)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_nullable_legacy_condition"
down_revision: str | None = "0004_study_telemetry_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("ai_conversations") as batch_op:
        batch_op.alter_column(
            "condition",
            existing_type=sa.String(length=1),
            nullable=True,
        )


def downgrade() -> None:
    op.execute("UPDATE ai_conversations SET condition = 'B' WHERE condition IS NULL")
    with op.batch_alter_table("ai_conversations") as batch_op:
        batch_op.alter_column(
            "condition",
            existing_type=sa.String(length=1),
            nullable=False,
        )
