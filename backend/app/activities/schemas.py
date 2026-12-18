"""Request and response models for /api/v1/pets/{pet_id}/activities."""

import uuid
from datetime import date, datetime
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.activities.models import (
    DESCRIPTION_MAX,
    TAG_MAX,
    TAGS_PER_ACTIVITY,
    TITLE_MAX,
    ActivityType,
    DateSource,
    InputSource,
)
from app.core.dates_ko import TimeOfDay

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TITLE_MAX)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX)]


def normalize_tag(tag: str) -> str:
    """Tags are stored without '#', surrounding spaces or inner whitespace runs."""
    return " ".join(tag.strip().lstrip("#").split())


def clean_tags(tags: list[str]) -> list[str]:
    seen: list[str] = []
    for raw in tags:
        tag = normalize_tag(raw)
        if tag and tag not in seen:
            seen.append(tag)
    return seen


class ActivityOut(BaseModel):
    id: uuid.UUID
    pet_id: uuid.UUID
    type: ActivityType = Field(description="walk(산책) | vet(병원) | grooming(미용) | other(기타)")
    title: str
    description: str
    occurred_on: date = Field(description="활동일 (Asia/Seoul)")
    date_source: DateSource = Field(
        description="user: 사용자가 말한 날짜, posting_default: 날짜를 말하지 않아 게시일 사용"
    )
    time_of_day: TimeOfDay | None = Field(description="사용자가 말한 시간대. 없으면 null")
    occurred_at: datetime | None = Field(description="사용자가 말한 실제 시각. 없으면 null")
    posted_at: datetime = Field(description="게시(입력) 시각")
    input_source: InputSource
    tags: list[str]
    photo_ids: list[uuid.UUID] = Field(default=[], description="연결된 사진 id (사진첩)")
    source_message_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ActivityList(BaseModel):
    items: list[ActivityOut]
    next_cursor: str | None


class ActivityUpdate(BaseModel):
    """Only the fields sent change. `time_of_day: null` clears the time of day."""

    type: ActivityType | None = None
    title: Title | None = None
    description: Description | None = None
    occurred_on: date | None = None
    time_of_day: TimeOfDay | None = None
    tags: list[str] | None = Field(default=None, max_length=TAGS_PER_ACTIVITY)
    update_linked_photos: bool = Field(
        default=False,
        description="활동일을 바꿀 때 연결된 사진의 날짜도 같이 바꿀지. 기본은 사진 날짜 유지",
    )

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        tags = clean_tags(value)
        if any(len(tag) > TAG_MAX for tag in tags):
            raise ValueError(f"태그는 {TAG_MAX}자 이내로 입력해 주세요.")
        return tags

    @model_validator(mode="after")
    def _not_null(self) -> Self:
        for field in ("type", "title", "description", "occurred_on", "tags"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field}은(는) 비울 수 없어요.")
        return self
