"""Persist AI conversations and idempotent turn checkpoints."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_conversations"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("owner_id", sa.String(length=200), nullable=False),
        sa.Column("condition", sa.String(length=1), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("busy", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_conversations_owner_id", "ai_conversations", ["owner_id"])
    op.create_table(
        "ai_turns",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column("message_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("prompt", sa.String(length=4000), nullable=False),
        sa.Column("reply", sa.String(length=12000), nullable=True),
        sa.Column("usage", sa.JSON(), nullable=False),
        sa.Column("message_history", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["ai_conversations.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("conversation_id", "message_id"),
        sa.UniqueConstraint("conversation_id", "version"),
    )
    op.create_index("ix_ai_turns_conversation_id", "ai_turns", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_ai_turns_conversation_id", table_name="ai_turns")
    op.drop_table("ai_turns")
    op.drop_index("ix_ai_conversations_owner_id", table_name="ai_conversations")
    op.drop_table("ai_conversations")
