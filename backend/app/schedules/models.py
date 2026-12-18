"""Schedules and their occurrences (step 12: FR-045~FR-050, DECISIONS.md D-13).

A schedule is one plan or a repeating series (RRULE). Occurrences are materialized for a rolling
window so each one can have its own status, edits and linked activity (FR-047, FR-048).
Completing an occurrence never creates an activity and never changes stats (FR-054, FR-056).
"""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, OwnedByPetMixin, TimestampMixin, UUIDPrimaryKeyMixin

TITLE_MAX = 60


class ScheduleType(StrEnum):
    WALK = "walk"
    VET = "vet"
    GROOMING = "grooming"
    HEALTH = "health"  # medicine and prevention reminders. Never an activity type.
    OTHER = "other"


class OccurrenceStatus(StrEnum):
    PLANNED = "planned"
    DONE = "done"
    SKIPPED = "skipped"


def _in(values: type[StrEnum], column: str) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in values)})"


class Schedule(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "schedules"
    __table_args__ = (
        CheckConstraint(_in(ScheduleType, "type"), name="type"),
        CheckConstraint(f"char_length(title) BETWEEN 1 AND {TITLE_MAX}", name="title_length"),
    )

    title: Mapped[str] = mapped_column(String(TITLE_MAX), nullable=False)
    type: Mapped[str] = mapped_column(String(15), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rrule: Mapped[str | None] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(40), nullable=False, default="Asia/Seoul")
    reminder_offset_minutes: Mapped[int | None] = mapped_column(Integer)
    # Occurrences exist up to this day (inclusive). Only repeating schedules move it forward.
    generated_until: Mapped[date] = mapped_column(Date, nullable=False)
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL")
    )


class ScheduleOccurrence(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "schedule_occurrences"
    __table_args__ = (
        UniqueConstraint("schedule_id", "original_start"),
        CheckConstraint(_in(OccurrenceStatus, "status"), name="status"),
    )

    schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schedules.id", ondelete="CASCADE"), index=True
    )
    original_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    title_override: Mapped[str | None] = mapped_column(String(TITLE_MAX))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="planned")
    # Deleting the activity keeps the occurrence and its status (SET NULL).
    activity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("activities.id", ondelete="SET NULL"), index=True
    )
