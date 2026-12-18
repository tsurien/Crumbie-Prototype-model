"""Declarative base, naming conventions and shared column mixins.

Every table:
- `id`: UUID v7 generated in Python (DECISIONS.md D-15)
- `created_at`, `updated_at`: timestamptz, stored in UTC (D-14)
Personal data tables also get `user_id` (and `pet_id`) with ON DELETE CASCADE (D-20).
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, MetaData, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column
from uuid_utils.compat import uuid7

KNOWLEDGE_SCHEMA = "knowledge"

# Stable constraint names so Alembic autogenerate produces the same diff on every machine.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {  # noqa: RUF012 (SQLAlchemy reads this class attribute)
        datetime: DateTime(timezone=True),
        uuid.UUID: UUID(as_uuid=True),
    }


def new_id() -> uuid.UUID:
    """Time-ordered UUID v7 (sortable, good index locality, not guessable)."""
    return uuid7()


def utcnow() -> datetime:
    return datetime.now(UTC)


def trigram_index(table: str, column: str) -> Index:
    """GIN trigram index so `ILIKE '%word%'` stays fast on Korean text (DECISIONS.md S8-02)."""
    return Index(
        f"ix_{table}_{column}_trgm",
        column,
        postgresql_using="gin",
        postgresql_ops={column: "gin_trgm_ops"},
    )


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)


class TimestampMixin:
    # Types are explicit so the mixins stay correct on any declarative base.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class OwnedByUserMixin:
    """Row belongs to one user. Deleting the user deletes the row (account withdrawal, FR-059)."""

    @declared_attr
    def user_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(
            UUID(as_uuid=True),
            ForeignKey("users.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )


class OwnedByPetMixin(OwnedByUserMixin):
    """Row belongs to one pet of one user. Keeps pet_id on every personal table for P3."""

    @declared_attr
    def pet_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(
            UUID(as_uuid=True),
            ForeignKey("pets.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
