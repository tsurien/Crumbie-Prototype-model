"""step 8 photo search

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-17 03:51:54.098983+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Trigram matching for Korean substring search (DECISIONS.md S8-02).
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "photo_search_states",
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("conditions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result_photo_ids", postgresql.ARRAY(sa.UUID()), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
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
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_photo_search_states_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_photo_search_states_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_photo_search_states")),
        sa.UniqueConstraint("conversation_id", name=op.f("uq_photo_search_states_conversation_id")),
    )
    op.create_index(
        op.f("ix_photo_search_states_user_id"), "photo_search_states", ["user_id"], unique=False
    )
    op.create_index(
        "ix_activities_description_trgm",
        "activities",
        ["description"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"description": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_activities_title_trgm",
        "activities",
        ["title"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_activity_tags_tag_trgm",
        "activity_tags",
        ["tag"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"tag": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_photo_tags_tag_trgm",
        "photo_tags",
        ["tag"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"tag": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_photos_comment_trgm",
        "photos",
        ["comment"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"comment": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index(
        "ix_photos_comment_trgm",
        table_name="photos",
        postgresql_using="gin",
        postgresql_ops={"comment": "gin_trgm_ops"},
    )
    op.drop_index(
        "ix_photo_tags_tag_trgm",
        table_name="photo_tags",
        postgresql_using="gin",
        postgresql_ops={"tag": "gin_trgm_ops"},
    )
    op.drop_index(
        "ix_activity_tags_tag_trgm",
        table_name="activity_tags",
        postgresql_using="gin",
        postgresql_ops={"tag": "gin_trgm_ops"},
    )
    op.drop_index(
        "ix_activities_title_trgm",
        table_name="activities",
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.drop_index(
        "ix_activities_description_trgm",
        table_name="activities",
        postgresql_using="gin",
        postgresql_ops={"description": "gin_trgm_ops"},
    )
    op.drop_index(op.f("ix_photo_search_states_user_id"), table_name="photo_search_states")
    op.drop_table("photo_search_states")
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
