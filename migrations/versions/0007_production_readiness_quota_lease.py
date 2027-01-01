"""Expand-Contract schema for atomic quota ledger, fenced leases, and TIMED_OUT semantics."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_prod_readiness_quota_lease"
down_revision: str | None = "0006_conv_crud_attachments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Expand phase: nullable/default columns only, VARCHAR status (no native PG ENUM).
    op.add_column(
        "ai_turns",
        sa.Column(
            "lease_epoch",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "ai_turns",
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "ai_turns",
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "ai_turns",
        sa.Column(
            "attempt_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "ai_turns",
        sa.Column(
            "max_attempts",
            sa.Integer(),
            nullable=False,
            server_default="3",
        ),
    )
    op.add_column(
        "ai_turns",
        sa.Column("error_code", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_ai_turns_status_lease_until",
        "ai_turns",
        ["status", "lease_until"],
    )
    op.create_index(
        "ix_ai_turns_status_deadline_at",
        "ai_turns",
        ["status", "deadline_at"],
    )

    op.create_table(
        "ai_user_quotas",
        sa.Column("owner_id", sa.String(length=200), primary_key=True),
        sa.Column("quota_date", sa.String(length=10), nullable=False),
        sa.Column(
            "active_runs",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "reserved_tokens",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "actual_tokens",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "ai_quota_reservations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(length=36),
            sa.ForeignKey("ai_turns.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("owner_id", sa.String(length=200), nullable=False),
        sa.Column("quota_date", sa.String(length=10), nullable=False),
        sa.Column("reserved_amount", sa.Integer(), nullable=False),
        sa.Column("settled_amount", sa.Integer(), nullable=True),
        sa.Column(
            "usage_status",
            sa.String(length=16),
            nullable=False,
            server_default="UNKNOWN",
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="RESERVED",
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_ai_quota_reservations_owner_id",
        "ai_quota_reservations",
        ["owner_id"],
    )
    op.create_index(
        "ix_ai_quota_reservations_status_expires",
        "ai_quota_reservations",
        ["status", "expires_at"],
    )


def downgrade() -> None:
    # Preserve TIMED_OUT semantics before rolling back to schema 0006:
    # map TIMED_OUT -> FAILED while tagging error_code='RUN_TIMED_OUT' in usage JSON.
    conn = op.get_bind()
    dialect = conn.dialect.name
    if dialect == "postgresql":
        conn.execute(
            sa.text(
                """
                UPDATE ai_turns
                SET status = 'FAILED',
                    usage = '{"error_code":"RUN_TIMED_OUT"}'::jsonb || COALESCE(usage::jsonb, '{}'::jsonb)
                WHERE status = 'TIMED_OUT'
                """
            )
        )
    else:
        rows = conn.execute(
            sa.text("SELECT id, usage FROM ai_turns WHERE status = 'TIMED_OUT'")
        ).fetchall()
        import json

        for row_id, raw_usage in rows:
            parsed = (
                json.loads(raw_usage)
                if isinstance(raw_usage, str) and raw_usage
                else (dict(raw_usage) if isinstance(raw_usage, dict) else {})
            )
            parsed.setdefault("error_code", "RUN_TIMED_OUT")
            conn.execute(
                sa.text(
                    "UPDATE ai_turns SET status = 'FAILED', usage = :usage WHERE id = :id"
                ),
                {"id": row_id, "usage": json.dumps(parsed)},
            )

    op.drop_index(
        "ix_ai_quota_reservations_status_expires",
        table_name="ai_quota_reservations",
    )
    op.drop_index(
        "ix_ai_quota_reservations_owner_id",
        table_name="ai_quota_reservations",
    )
    op.drop_table("ai_quota_reservations")
    op.drop_table("ai_user_quotas")
    op.drop_index("ix_ai_turns_status_deadline_at", table_name="ai_turns")
    op.drop_index("ix_ai_turns_status_lease_until", table_name="ai_turns")
    op.drop_column("ai_turns", "error_code")
    op.drop_column("ai_turns", "max_attempts")
    op.drop_column("ai_turns", "attempt_count")
    op.drop_column("ai_turns", "cancel_requested_at")
    op.drop_column("ai_turns", "deadline_at")
    op.drop_column("ai_turns", "lease_epoch")
