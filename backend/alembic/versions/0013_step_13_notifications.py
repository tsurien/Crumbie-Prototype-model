"""step 13 notification inbox, preferences and mail queue

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def common_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "notifications",
        *common_columns(),
        sa.Column(
            "occurrence_id",
            sa.UUID(),
            sa.ForeignKey("schedule_occurrences.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "guidance_event_id",
            sa.UUID(),
            sa.ForeignKey("guidance_events.id", ondelete="SET NULL"),
            unique=True,
        ),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("notify_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target_id", sa.UUID(), nullable=False),
        sa.Column("target_date", sa.Date()),
        sa.UniqueConstraint("occurrence_id", "target_date"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index("ix_notifications_notify_at", "notifications", ["notify_at"])
    op.create_table(
        "notification_settings",
        *common_columns(),
        sa.Column("default_reminder", sa.String(5), nullable=False),
        sa.Column("email_enabled", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("user_id"),
    )
    op.create_table(
        "outbound_emails",
        *common_columns(),
        sa.Column(
            "notification_id",
            sa.UUID(),
            sa.ForeignKey("notifications.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column("recipient_hash", sa.String(64), nullable=False),
        sa.Column("occurrence_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'cancelled')",
            name=op.f("ck_outbound_emails_status"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_outbound_emails_attempts")),
    )
    op.create_index("ix_outbound_emails_user_id", "outbound_emails", ["user_id"])
    op.create_index("ix_outbound_emails_next_attempt_at", "outbound_emails", ["next_attempt_at"])


def downgrade() -> None:
    op.drop_table("outbound_emails")
    op.drop_table("notification_settings")
    op.drop_table("notifications")
