"""step 11 diaries and independent photo copies

Revision ID: 0014
Revises: 0013
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def common() -> list[sa.Column]:
    return [
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "pet_id", sa.UUID(), sa.ForeignKey("pets.id", ondelete="CASCADE"), nullable=False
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
        "diaries",
        *common(),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("topic", sa.String(100), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("paragraphs", postgresql.JSONB(), nullable=False),
        sa.Column("candidate_photo_ids", postgresql.JSONB(), nullable=False),
        sa.Column("failure_code", sa.String(40)),
        sa.Column("job_locked_at", sa.DateTime(timezone=True)),
        sa.Column("job_attempts", sa.Integer(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('generating', 'draft', 'approved', 'failed')",
            name=op.f("ck_diaries_status"),
        ),
        sa.CheckConstraint("period_start <= period_end", name=op.f("ck_diaries_period")),
    )
    for column in ("user_id", "pet_id", "status"):
        op.create_index(f"ix_diaries_{column}", "diaries", [column])
    op.create_table(
        "diary_photos",
        *common(),
        sa.Column(
            "diary_id", sa.UUID(), sa.ForeignKey("diaries.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("source_photo_id", sa.UUID(), sa.ForeignKey("photos.id", ondelete="SET NULL")),
        sa.Column("storage_key", sa.String(200), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        sa.Column("caption", sa.String(200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
    )
    for column in ("user_id", "pet_id", "diary_id", "source_photo_id"):
        op.create_index(f"ix_diary_photos_{column}", "diary_photos", [column])
    op.create_foreign_key(
        "fk_share_links_diary_id_diaries",
        "share_links",
        "diaries",
        ["diary_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_share_links_diary_id", "share_links", ["diary_id"])


def downgrade() -> None:
    op.drop_index("ix_share_links_diary_id", table_name="share_links")
    op.drop_constraint("fk_share_links_diary_id_diaries", "share_links", type_="foreignkey")
    op.drop_table("diary_photos")
    op.drop_table("diaries")
