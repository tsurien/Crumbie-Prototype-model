"""Diary API contracts."""

import uuid
from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator


class SourceRef(BaseModel):
    type: Literal["activity", "health_note", "weight", "medical_visit", "photo"]
    id: uuid.UUID


class Paragraph(BaseModel):
    text: str = Field(min_length=1, max_length=3000)
    sources: list[SourceRef] = Field(default_factory=list, max_length=20)

    @field_validator("text")
    @classmethod
    def text_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("내용을 입력해 주세요.")
        return value


class DiaryCreate(BaseModel):
    period_start: date
    period_end: date
    topic: str = Field(default="", max_length=100)
    confirm_large_range: bool = False

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.period_start > self.period_end:
            raise ValueError("시작일이 끝일보다 늦을 수 없어요.")
        return self


class PhotoCandidate(BaseModel):
    id: uuid.UUID
    url: str
    caption: str
    date: date


class DiaryPhotoOut(BaseModel):
    id: uuid.UUID
    url: str
    caption: str


class DiaryOut(BaseModel):
    id: uuid.UUID
    status: Literal["generating", "draft", "approved", "failed"]
    title: str
    period_start: date
    period_end: date
    topic: str
    paragraphs: list[Paragraph]
    photos: list[DiaryPhotoOut]
    candidates: list[PhotoCandidate]
    failure_code: str | None
    created_at: datetime
    approved_at: datetime | None


class DiaryCreateOut(BaseModel):
    status: Literal["generating", "range_confirm"]
    diary_id: uuid.UUID | None = None
    record_count: int


class DiarySummary(BaseModel):
    id: uuid.UUID
    title: str
    period_start: date
    period_end: date
    topic: str
    cover_photo_url: str | None
    created_at: datetime


class DiaryList(BaseModel):
    items: list[DiarySummary]
    next_cursor: str | None


class DiaryPendingSummary(BaseModel):
    id: uuid.UUID
    status: Literal["generating", "draft", "failed"]
    title: str
    period_start: date
    period_end: date
    topic: str
    created_at: datetime


class DiaryPendingList(BaseModel):
    items: list[DiaryPendingSummary]
    next_cursor: str | None


class DiaryApprove(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=100)
    photo_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("제목을 입력해 주세요.")
        return value.strip()


class DiaryUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    paragraphs: list[Paragraph] | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("제목을 입력해 주세요.")
        return value.strip() if value is not None else None


class DiaryShareCreate(BaseModel):
    include_title: Literal[True] = True
    include_body: bool = True
    photo_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2)
    expires_in_days: Literal[7] = 7


class DiaryShareOut(BaseModel):
    id: uuid.UUID
    expires_at: datetime
    created_at: datetime
    url: str | None = None
    include_title: bool
    include_body: bool
    photo_ids: list[uuid.UUID]


class PublicDiaryOut(BaseModel):
    target_type: Literal["diary"] = "diary"
    title: str | None
    paragraphs: list[str] | None
    photo_urls: list[str]
    expires_at: datetime
