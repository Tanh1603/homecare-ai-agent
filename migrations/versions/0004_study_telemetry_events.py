"""Add AI-owned privacy-safe study telemetry events table (Phase 08)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_study_telemetry_events"
down_revision: str | None = "0003_resumable_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_study_telemetry_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("owner_id", sa.String(length=200), nullable=False),
        sa.Column("study_session_id", sa.String(length=64), nullable=False),
        sa.Column("study_condition", sa.String(length=16), nullable=False),
        sa.Column("task_code", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("screen_name", sa.String(length=100), nullable=True),
        sa.Column("action_name", sa.String(length=100), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("run_id", sa.String(length=36), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=True),
        sa.Column("client_timestamp_ms", sa.BigInteger(), nullable=True),
        sa.Column("event_meta", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_ai_study_telemetry_events_owner_id",
        "ai_study_telemetry_events",
        ["owner_id"],
    )
    op.create_index(
        "ix_ai_study_telemetry_events_study_session_id",
        "ai_study_telemetry_events",
        ["study_session_id"],
    )
    op.create_index(
        "ix_ai_study_telemetry_events_study_condition",
        "ai_study_telemetry_events",
        ["study_condition"],
    )
    op.create_index(
        "ix_ai_study_telemetry_events_task_code",
        "ai_study_telemetry_events",
        ["task_code"],
    )
    op.create_index(
        "ix_ai_study_telemetry_events_event_type",
        "ai_study_telemetry_events",
        ["event_type"],
    )
    op.create_index(
        "ix_ai_study_telemetry_events_created_at",
        "ai_study_telemetry_events",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_table("ai_study_telemetry_events")
