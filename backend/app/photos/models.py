"""Photo album tables (step 7, FR-016~023, FR-064, FR-065).

Three dates are kept apart (FR-020):
- `taken_at`: capture time, from EXIF or typed by the user. A reference value only.
- `activity_date`: the day shown in the album and calendar. Defaults to the posting day.
- `posted_at`: when the photo was uploaded.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.activities.models import DateSource, TagOrigin
from app.core.models import (
    Base,
    OwnedByPetMixin,
    OwnedByUserMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    trigram_index,
)

COMMENT_MAX = 200
TAG_MAX = 20
TAGS_PER_PHOTO = 10


def _in(values: type, column: str) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in values)})"  # type: ignore[attr-defined]


class Photo(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "photos"
    __table_args__ = (
        CheckConstraint(_in(DateSource, "activity_date_source"), name="activity_date_source"),
        trigram_index("photos", "comment"),
    )

    # Deleting an activity keeps its photos (FR-065): SET NULL.
    activity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("activities.id", ondelete="SET NULL"), index=True
    )
    storage_key: Mapped[str] = mapped_column(String(200), nullable=False)
    thumbnail_key: Mapped[str] = mapped_column(String(200), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activity_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    activity_date_source: Mapped[str] = mapped_column(String(20), nullable=False)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    comment: Mapped[str] = mapped_column(String(COMMENT_MAX), nullable=False, default="")

    tags: Mapped[list["PhotoTag"]] = relationship(
        back_populates="photo",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="PhotoTag.created_at, PhotoTag.tag",
        lazy="selectin",
    )


class PhotoTag(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    __tablename__ = "photo_tags"
    __table_args__ = (
        UniqueConstraint("photo_id", "tag"),
        CheckConstraint(_in(TagOrigin, "origin"), name="origin"),
        CheckConstraint(f"char_length(tag) BETWEEN 1 AND {TAG_MAX}", name="tag_length"),
        trigram_index("photo_tags", "tag"),
    )

    photo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), index=True, nullable=False
    )
    tag: Mapped[str] = mapped_column(String(TAG_MAX), nullable=False)
    origin: Mapped[str] = mapped_column(String(10), nullable=False)

    photo: Mapped[Photo] = relationship(back_populates="tags")


class ShareLink(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    """Public link for one photo (diaries use `diary_id` from step 11). Only a hash is stored."""

    __tablename__ = "share_links"
    __table_args__ = (CheckConstraint("num_nonnulls(photo_id, diary_id) = 1", name="one_target"),)

    # Deleting the original makes the link useless at once (FR-023, FR-044): CASCADE.
    photo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), index=True
    )
    diary_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("diaries.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    shared_fields: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
