"""Deterministic photo search over metadata (step 8, FR-066).

The LLM only turns the user's words into `SearchConditions` (app/chat/photo_search.py).
This module runs the search in plain SQL over: the photo's album date, its comment and tags,
and the linked activity's type, title, description and tags. It never looks at the picture
itself (planning doc 6.2): if the metadata says nothing about "바다", the photo does not match.

Words match as plain substrings (`ILIKE '%word%'`): "바다" finds "바다에서" but not "바닷가"
(the spelling changes), because there is no Korean morphology engine (DECISIONS.md S8-02).
Trigram indexes keep it fast.
"""

import uuid
from datetime import date

from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.orm import Session

from app.activities.models import Activity, ActivityTag
from app.photos.models import Photo, PhotoTag

MAX_RESULTS = 60
SEARCHABLE_TYPES = ("walk", "vet", "grooming", "other")
TYPE_LABEL = {"walk": "산책", "vet": "병원", "grooming": "미용", "other": "기타 활동"}


class SearchConditions(BaseModel):
    """What is being searched. Every filled field narrows the result (AND)."""

    date_from: date | None = Field(default=None, description="이 날짜부터 (사진첩 날짜 기준)")
    date_to: date | None = Field(default=None, description="이 날짜까지")
    keywords: list[str] = Field(
        default=[], description="코멘트·태그·연결 활동 설명에 들어 있어야 하는 단어 (모두)"
    )
    activity_types: list[str] = Field(
        default=[], description="연결된 활동 유형 중 하나 (walk·vet·grooming·other)"
    )
    tags: list[str] = Field(default=[], description="사진 또는 연결 활동의 태그 (모두)")

    def is_empty(self) -> bool:
        return not (
            self.date_from or self.date_to or self.keywords or self.activity_types or self.tags
        )

    def summary(self) -> str:
        parts: list[str] = []
        if self.date_from or self.date_to:
            start = self.date_from.isoformat() if self.date_from else ""
            end = self.date_to.isoformat() if self.date_to else ""
            parts.append(f"기간 {start} ~ {end}".strip())
        if self.activity_types:
            parts.append("활동 " + ", ".join(TYPE_LABEL.get(t, t) for t in self.activity_types))
        if self.keywords:
            parts.append("단어 " + ", ".join(self.keywords))
        if self.tags:
            parts.append("태그 " + ", ".join(f"#{t}" for t in self.tags))
        return " · ".join(parts)


def _contains(column: ColumnElement[str], word: str) -> ColumnElement[bool]:
    escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{escaped}%", escape="\\")


def _word_in_metadata(word: str, *, include_text: bool) -> ColumnElement[bool]:
    """Photo or its linked activity mentions `word` (tags always, free text when asked)."""
    linked_tags = select(ActivityTag.activity_id).where(_contains(ActivityTag.tag, word))
    photo_tags = select(PhotoTag.photo_id).where(_contains(PhotoTag.tag, word))
    clauses: list[ColumnElement[bool]] = [
        Photo.id.in_(photo_tags),
        Photo.activity_id.in_(linked_tags),
    ]
    if include_text:
        linked_text = select(Activity.id).where(
            or_(_contains(Activity.title, word), _contains(Activity.description, word))
        )
        clauses += [_contains(Photo.comment, word), Photo.activity_id.in_(linked_text)]
    return or_(*clauses)


def search_photos(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    conditions: SearchConditions,
    limit: int = MAX_RESULTS,
) -> list[Photo]:
    """Matching photos, newest album day first. Empty conditions match nothing."""
    if conditions.is_empty():
        return []
    filters: list[ColumnElement[bool]] = [Photo.user_id == user_id, Photo.pet_id == pet_id]
    if conditions.date_from:
        filters.append(Photo.activity_date >= conditions.date_from)
    if conditions.date_to:
        filters.append(Photo.activity_date <= conditions.date_to)
    if conditions.activity_types:
        typed = select(Activity.id).where(Activity.type.in_(conditions.activity_types))
        filters.append(Photo.activity_id.in_(typed))
    filters += [_word_in_metadata(word, include_text=True) for word in conditions.keywords]
    filters += [_word_in_metadata(tag, include_text=False) for tag in conditions.tags]
    query = select(Photo).where(and_(*filters))
    return list(
        db.scalars(query.order_by(Photo.activity_date.desc(), Photo.id.desc()).limit(limit))
    )
