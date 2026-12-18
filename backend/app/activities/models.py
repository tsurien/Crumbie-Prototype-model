"""Activities: confirmed life records saved from the chatbot (step 6, FR-024~027, NFR-011).

Statistics (step 12) count only walk / vet / grooming rows (FR-050). `other` keeps life
records that are none of the three (DECISIONS.md S6-01) and is never counted.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.dates_ko import TimeOfDay
from app.core.models import (
    Base,
    OwnedByPetMixin,
    OwnedByUserMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    trigram_index,
)

TITLE_MAX = 60
DESCRIPTION_MAX = 1000
RAW_TEXT_MAX = 2000
TAG_MAX = 20
TAGS_PER_ACTIVITY = 10


class ActivityType(StrEnum):
    WALK = "walk"
    VET = "vet"
    GROOMING = "grooming"
    OTHER = "other"


ACTIVITY_LABEL = {
    ActivityType.WALK: "산책",
    ActivityType.VET: "병원",
    ActivityType.GROOMING: "미용",
    ActivityType.OTHER: "기타",
}
COUNTED_TYPES = (ActivityType.WALK, ActivityType.VET, ActivityType.GROOMING)


class DateSource(StrEnum):
    USER = "user"  # the user said the date
    POSTING_DEFAULT = "posting_default"  # no date given: posting date (planning doc 3.1-4)


class InputSource(StrEnum):
    TEXT = "text"
    VOICE = "voice"


class TagOrigin(StrEnum):
    AUTO = "auto"
    MANUAL = "manual"


def _in(values: type[StrEnum], column: str) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in values)})"


class Activity(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "activities"
    __table_args__ = (
        # One message item is saved once even if the message is processed twice (NFR-013).
        UniqueConstraint("source_message_id", "item_index"),
        CheckConstraint(_in(ActivityType, "type"), name="type"),
        CheckConstraint(_in(DateSource, "date_source"), name="date_source"),
        CheckConstraint(
            f"time_of_day IS NULL OR {_in(TimeOfDay, 'time_of_day')}", name="time_of_day"
        ),
        CheckConstraint(_in(InputSource, "input_source"), name="input_source"),
        CheckConstraint(f"char_length(title) BETWEEN 1 AND {TITLE_MAX}", name="title_length"),
        trigram_index("activities", "title"),
        trigram_index("activities", "description"),
    )

    type: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(TITLE_MAX), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    date_source: Mapped[str] = mapped_column(String(20), nullable=False)
    time_of_day: Mapped[str | None] = mapped_column(String(20))
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    input_source: Mapped[str] = mapped_column(String(10), nullable=False)
    # Deleting the conversation keeps the record (FR-061): SET NULL.
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL"), index=True
    )
    item_index: Mapped[int | None] = mapped_column(Integer)

    tags: Mapped[list["ActivityTag"]] = relationship(
        back_populates="activity",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ActivityTag.created_at, ActivityTag.tag",
        lazy="selectin",
    )


class ActivityTag(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    __tablename__ = "activity_tags"
    __table_args__ = (
        UniqueConstraint("activity_id", "tag"),
        CheckConstraint(_in(TagOrigin, "origin"), name="origin"),
        CheckConstraint(f"char_length(tag) BETWEEN 1 AND {TAG_MAX}", name="tag_length"),
        trigram_index("activity_tags", "tag"),
    )

    activity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("activities.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    tag: Mapped[str] = mapped_column(String(TAG_MAX), nullable=False)
    origin: Mapped[str] = mapped_column(String(10), nullable=False)

    activity: Mapped[Activity] = relationship(back_populates="tags")
