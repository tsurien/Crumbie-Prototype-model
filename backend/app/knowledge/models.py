"""RAG knowledge tables (step 10: FR-053~FR-055, NFR-021, NFR-022).

- `knowledge.knowledge_documents` / `knowledge.knowledge_chunks`: reviewed general knowledge only.
  No personal data ever goes into the `knowledge` schema (DECISIONS.md D-21).
- `public.guidance_events`: one row per warning or answer shown to a user. The UNIQUE
  `dedupe_key` makes the same intake event produce only one *new* event (NFR-024).
"""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from app.core.models import (
    KNOWLEDGE_SCHEMA,
    Base,
    OwnedByPetMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

EMBEDDING_DIM = 1536  # text-embedding-3-small (DECISIONS.md D-07); changing it needs a migration


class Vector(UserDefinedType):
    """Minimal pgvector column type, so the app needs no extra Python package."""

    cache_ok = True

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def get_col_spec(self, **kw: Any) -> str:
        return f"vector({self.dim})"

    def bind_processor(self, dialect: Any) -> Any:
        def process(value: list[float] | None) -> str | None:
            return None if value is None else "[" + ",".join(f"{v:.8g}" for v in value) + "]"

        return process

    def result_processor(self, dialect: Any, coltype: Any) -> Any:
        def process(value: str | None) -> list[float] | None:
            return None if value is None else [float(v) for v in value.strip("[]").split(",")]

        return process


class KnowledgeDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint("species IN ('dog', 'cat', 'both')", name="species"),
        CheckConstraint("category IN ('food', 'disease')", name="category"),
        CheckConstraint("review_status IN ('reviewed', 'pending')", name="review_status"),
        UniqueConstraint("doc_key", name="doc_key"),
        {"schema": KNOWLEDGE_SCHEMA},
    )

    # Stable identity for re-ingestion: "<category>:<species>:<subject>" (see ingest.py).
    doc_key: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(10), nullable=False)
    species: Mapped[str] = mapped_column(String(5), nullable=False)
    subject: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    aliases: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    severity: Mapped[str | None] = mapped_column(String(10))  # food only: danger|caution|safe
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_org: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    license_note: Mapped[str] = mapped_column(String(300), nullable=False)
    review_status: Mapped[str] = mapped_column(String(10), nullable=False)
    reviewed_by: Mapped[str] = mapped_column(String(100), nullable=False)
    reviewed_at: Mapped[date] = mapped_column(Date, nullable=False)
    source_updated_on: Mapped[date] = mapped_column(Date, nullable=False)
    is_sample: Mapped[bool] = mapped_column(nullable=False, default=False)


class KnowledgeChunk(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = {"schema": KNOWLEDGE_SCHEMA}  # noqa: RUF012

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{KNOWLEDGE_SCHEMA}.knowledge_documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM), nullable=False)


class GuidanceEvent(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "guidance_events"
    __table_args__ = (
        CheckConstraint("kind IN ('food_warning', 'food_answer', 'disease_answer')", name="kind"),
        UniqueConstraint("dedupe_key", name="dedupe_key"),
    )

    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL")
    )
    knowledge_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{KNOWLEDGE_SCHEMA}.knowledge_documents.id", ondelete="SET NULL"),
    )
    kind: Mapped[str] = mapped_column(String(15), nullable=False)
    subject: Mapped[str] = mapped_column(String(100), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
