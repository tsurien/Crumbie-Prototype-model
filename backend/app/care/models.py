"""Health care tables (step 9: FR-013, FR-028~FR-037, NFR-007).

- `weight_measurements`, `health_notes`: small records typed in chat or by hand.
- `medical_visits`: created only from an approved medical document (FR-030). Never an activity,
  so it is not counted in activity stats (FR-056).
- `temp_documents`: a document waiting for review. The original lives in TEMP storage and is
  deleted on every outcome; only this row (without the text) remains for a short time.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, OwnedByPetMixin, TimestampMixin, UUIDPrimaryKeyMixin

TEXT_MAX = 500
WEIGHT_MIN_KG = Decimal("0.05")
WEIGHT_MAX_KG = Decimal("150")


class WeightSource(StrEnum):
    CHAT = "chat"
    MANUAL = "manual"
    DOCUMENT = "document"


class NoteKind(StrEnum):
    SYMPTOM = "symptom"
    MEDICATION = "medication"
    OTHER = "other"


class VisitKind(StrEnum):
    CONSULTATION = "consultation"
    TEST = "test"
    PRESCRIPTION = "prescription"
    VACCINATION = "vaccination"


class DocStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    NEEDS_CONFIRMATION = "needs_confirmation"  # masking left doubts: ask before sending out
    REVIEW = "review"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"
    EXPIRED = "expired"


def _in(values: type[StrEnum], column: str) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in values)})"


class MedicalVisit(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "medical_visits"
    __table_args__ = (CheckConstraint(_in(VisitKind, "kind"), name="kind"),)

    visited_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    hospital_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    summary: Mapped[str] = mapped_column(String(TEXT_MAX), nullable=False, default="")
    items: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_via: Mapped[str] = mapped_column(String(20), nullable=False, default="document")


class WeightMeasurement(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "weight_measurements"
    __table_args__ = (
        CheckConstraint(_in(WeightSource, "source"), name="source"),
        CheckConstraint("weight_kg > 0 AND weight_kg <= 150", name="weight_range"),
    )

    measured_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    medical_visit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("medical_visits.id", ondelete="SET NULL"), index=True
    )
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL")
    )
    raw_text: Mapped[str] = mapped_column(String(TEXT_MAX), nullable=False, default="")


class HealthNote(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "health_notes"
    __table_args__ = (CheckConstraint(_in(NoteKind, "kind"), name="kind"),)

    noted_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(15), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    medical_visit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("medical_visits.id", ondelete="SET NULL"), index=True
    )
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL")
    )


class TempDocument(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "temp_documents"
    __table_args__ = (CheckConstraint(_in(DocStatus, "status"), name="status"),)

    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="medical_document")
    status: Mapped[str] = mapped_column(String(25), nullable=False, index=True)
    # Cleared (NULL) as soon as the original is deleted.
    storage_key: Mapped[str | None] = mapped_column(String(200))
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # Masked extraction result shown to the user. No raw OCR text is ever stored here.
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    masked_count: Mapped[int] = mapped_column(nullable=False, default=0)
    needs_confirmation: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    error_code: Mapped[str | None] = mapped_column(String(50))
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("medical_visits.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )


class HealthProfile(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    """One row per pet (FR-030). NULL means "not recorded", which is not the same as "none"."""

    __tablename__ = "health_profiles"
    __table_args__ = (
        UniqueConstraint("pet_id", name="pet"),
        CheckConstraint("neutered IN ('yes', 'no')", name="neutered"),
    )

    neutered: Mapped[str | None] = mapped_column(String(3))
    allergies: Mapped[str | None] = mapped_column(String(200))  # 'none' = checked, no allergy
    conditions: Mapped[str | None] = mapped_column(String(200))  # 'none' = checked, no condition
