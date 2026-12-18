"""Request and response models for /api/v1/pets/{pet_id}/photos and share links."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.activities.models import ActivityType, DateSource
from app.activities.schemas import clean_tags
from app.photos.models import COMMENT_MAX, TAG_MAX, TAGS_PER_PHOTO

Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=COMMENT_MAX)]

# What a public share link may show besides the image (Q-16): only what the user picked.
ShareField = Literal["comment"]


class ActivityBrief(BaseModel):
    id: uuid.UUID
    type: ActivityType
    title: str
    occurred_on: date


class PhotoOut(BaseModel):
    id: uuid.UUID
    pet_id: uuid.UUID
    url: str = Field(
        description="원본 이미지 주소. 짧게 유효한 서명 주소라 만료되면 목록을 다시 불러온다"
    )
    thumbnail_url: str
    width: int
    height: int
    activity_date: date = Field(description="사진첩·캘린더에 보이는 날짜")
    activity_date_source: DateSource = Field(
        description="user: 사용자가 정한 날짜, posting_default: 날짜를 몰라 게시일 사용"
    )
    taken_at: datetime | None = Field(description="촬영 시각(참고값). 확인 안 되면 null")
    posted_at: datetime
    comment: str
    tags: list[str]
    activity_id: uuid.UUID | None
    activity: ActivityBrief | None = Field(description="연결된 활동. 없으면 null")
    created_at: datetime


class PhotoList(BaseModel):
    items: list[PhotoOut]
    next_cursor: str | None


class PhotoUploadResult(BaseModel):
    items: list[PhotoOut]


class PhotoUpdate(BaseModel):
    """Only the fields sent change."""

    comment: Comment | None = None
    tags: list[str] | None = Field(default=None, max_length=TAGS_PER_PHOTO)
    activity_date: date | None = None
    update_linked_activity: bool | None = Field(
        default=None,
        description="연결된 활동이 있을 때 날짜를 바꾸면 필수. true: 활동일도 같이 변경, "
        "false: 사진 날짜만 변경",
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
        for name in ("comment", "tags", "activity_date"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(
                    f"{name}은(는) 비울 수 없어요. 코멘트를 지우려면 빈 문자열을 보내세요."
                )
        return self


class LinkActivity(BaseModel):
    activity_id: uuid.UUID


class ShareLinkCreate(BaseModel):
    shared_fields: list[ShareField] = Field(
        default=[], description="이미지 말고 공개할 항목. 비우면 이미지만 공개"
    )
    expires_in_days: Literal[7] = Field(default=7, description="7일 고정")


class ShareLinkOut(BaseModel):
    id: uuid.UUID
    target_type: Literal["photo"]
    target_id: uuid.UUID
    shared_fields: list[ShareField]
    expires_at: datetime
    created_at: datetime
    url: str | None = Field(
        default=None, description="공유 주소. 만들 때 한 번만 알려 주고 이후 조회에서는 null"
    )


class PublicShareOut(BaseModel):
    """What anyone with the link may see. Nothing else about the user or the pet."""

    target_type: Literal["photo"]
    image_url: str
    thumbnail_url: str
    comment: str | None = None
    activity_date: date | None = None
    tags: list[str] | None = None
    pet_name: str | None = None
    expires_at: datetime
    og: dict[str, str] = Field(description="미리보기(og:title, og:description, og:image)")
