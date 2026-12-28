"""Add title, pinned to ai_conversations and attachments to ai_turns."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_conv_crud_attachments"
down_revision: str | None = "0005_nullable_legacy_condition"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ai_conversations",
        sa.Column("title", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "ai_conversations",
        sa.Column(
            "pinned",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "ai_turns",
        sa.Column("attachments", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("ai_turns", "attachments")
    op.drop_column("ai_conversations", "pinned")
    op.drop_column("ai_conversations", "title")
