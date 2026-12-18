"""step 2: pgvector extension and knowledge schema

Revision ID: 0001
Revises:
Create Date: 2026-12-16

No tables yet. UUIDs are generated in Python (uuid7), so pgcrypto is not needed.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # RAG knowledge lives apart from personal data (planning doc 4.4, DECISIONS.md D-21).
    op.execute("CREATE SCHEMA IF NOT EXISTS knowledge")


def downgrade() -> None:
    # Later migrations drop their own tables first, so a non-empty schema here is a bug.
    op.execute("DROP SCHEMA IF EXISTS knowledge")
    op.execute("DROP EXTENSION IF EXISTS vector")
