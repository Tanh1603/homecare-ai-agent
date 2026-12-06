"""Add turn fingerprint, task ledger ID, reply metadata, and busy lease expiration."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_turn_fingerprint_task_lease"
down_revision: str | None = "0001_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ai_conversations",
        sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "ai_conversations",
        sa.Column("active_task_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "ai_conversations",
        sa.Column("issued_refs", sa.JSON(), nullable=True),
    )
    op.execute(
        "UPDATE ai_conversations SET active_task_id = id WHERE active_task_id IS NULL"
    )

    op.add_column("ai_turns", sa.Column("task_id", sa.String(length=36), nullable=True))
    op.add_column(
        "ai_turns", sa.Column("fingerprint", sa.String(length=64), nullable=True)
    )
    op.add_column("ai_turns", sa.Column("reply_meta", sa.JSON(), nullable=True))
    op.execute("UPDATE ai_turns SET task_id = conversation_id WHERE task_id IS NULL")
    op.create_index("ix_ai_turns_task_id", "ai_turns", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_ai_turns_task_id", table_name="ai_turns")
    op.drop_column("ai_turns", "reply_meta")
    op.drop_column("ai_turns", "fingerprint")
    op.drop_column("ai_turns", "task_id")
    op.drop_column("ai_conversations", "issued_refs")
    op.drop_column("ai_conversations", "active_task_id")
    op.drop_column("ai_conversations", "busy_until")
