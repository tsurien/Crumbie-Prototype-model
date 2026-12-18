"""Diary drafts, approved records and independent image copies (step 11)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, OwnedByPetMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Diary(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "diaries"
    __table_args__ = (
        CheckConstraint("status IN ('generating', 'draft', 'approved', 'failed')", name="status"),
        CheckConstraint("period_start <= period_end", name="period"),
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    topic: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="generating", index=True
    )
    title: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    paragraphs: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    candidate_photo_ids: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    failure_code: Mapped[str | None] = mapped_column(String(40))
    job_locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    job_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DiaryPhoto(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "diary_photos"
    diary_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("diaries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_photo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("photos.id", ondelete="SET NULL"), index=True
    )
    storage_key: Mapped[str] = mapped_column(String(200), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    caption: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
