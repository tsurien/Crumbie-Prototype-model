"""Request and response bodies for health records and medical documents (step 9)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.care.models import TEXT_MAX

Kind = Literal["symptom", "medication", "other"]
VisitKindName = Literal["consultation", "test", "prescription", "vaccination"]
WEIGHT_FIELD = Field(gt=0, le=150, decimal_places=2, description="kg, 소수 둘째 자리까지")


class WeightCreate(BaseModel):
    measured_on: date | None = Field(default=None, description="없으면 오늘")
    weight_kg: Decimal = WEIGHT_FIELD


class WeightUpdate(BaseModel):
    measured_on: date | None = None
    weight_kg: Decimal | None = Field(default=None, gt=0, le=150, decimal_places=2)


class WeightOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    measured_on: date
    weight_kg: Decimal
    source: Literal["chat", "manual", "document"]
    medical_visit_id: uuid.UUID | None


class WeightList(BaseModel):
    items: list[WeightOut]
    next_cursor: str | None = None


class NoteCreate(BaseModel):
    noted_on: date | None = Field(default=None, description="없으면 오늘")
    kind: Kind
    text: str = Field(min_length=1, max_length=TEXT_MAX)


class NoteUpdate(BaseModel):
    noted_on: date | None = None
    kind: Kind | None = None
    text: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    noted_on: date
    kind: Kind
    text: str
    medical_visit_id: uuid.UUID | None


class NoteList(BaseModel):
    items: list[NoteOut]
    next_cursor: str | None = None


class VisitItem(BaseModel):
    """One line of a visit: a test result, a drug, a vaccine."""

    name: str = Field(min_length=1, max_length=100)
    value: str = Field(default="", max_length=100, description="검사 수치·용량 등")
    note: str = Field(default="", max_length=200)


class VisitUpdate(BaseModel):
    visited_on: date | None = None
    hospital_name: str | None = Field(default=None, max_length=100)
    kind: VisitKindName | None = None
    summary: str | None = Field(default=None, max_length=TEXT_MAX)
    items: list[VisitItem] | None = Field(default=None, max_length=30)


class VisitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    visited_on: date
    hospital_name: str
    kind: VisitKindName
    summary: str
    items: list[VisitItem]
    approved_at: datetime


class VisitList(BaseModel):
    items: list[VisitOut]
    next_cursor: str | None = None


# --- medical documents --------------------------------------------------------------------


class Draft(BaseModel):
    """What the AI read from the document, shown to the user. Nothing is saved yet."""

    visited_on: date | None = None
    hospital_name: str = Field(default="", max_length=100)
    kind: VisitKindName = "consultation"
    summary: str = Field(default="", max_length=TEXT_MAX)
    items: list[VisitItem] = Field(default_factory=list, max_length=30)
    weight_kg: Decimal | None = Field(default=None, gt=0, le=150, decimal_places=2)


class MaskingInfo(BaseModel):
    masked_count: int
    needs_confirmation: list[str] = Field(
        description="외부 AI로 보내기 전에 확인이 필요한 이유 (low_confidence, possible_identifier)"
    )


class DuplicateOut(BaseModel):
    id: uuid.UUID
    visited_on: date
    hospital_name: str


class DocumentOut(BaseModel):
    id: uuid.UUID
    status: Literal[
        "uploaded",
        "processing",
        "needs_confirmation",
        "review",
        "approved",
        "rejected",
        "failed",
        "expired",
    ]
    masking: MaskingInfo
    draft: Draft | None = None
    duplicates: list[DuplicateOut] = Field(default_factory=list)
    error_code: str | None = None
    expires_at: datetime
    visit_id: uuid.UUID | None = Field(default=None, description="승인 뒤 저장된 진료 기록")


class ConfirmMasking(BaseModel):
    proceed: bool = Field(description="true면 가린 글만 AI에 보내 읽는다. false면 취소")


class ApproveBody(BaseModel):
    fields: Draft = Field(description="사용자가 확인·수정한 최종 값")
    acknowledge_duplicate: bool = Field(default=False, description="비슷한 기록이 있어도 저장")


class HealthProfileBody(BaseModel):
    """null = 미기록. allergies/conditions의 'none' = 확인 후 없음."""

    neutered: Literal["yes", "no"] | None = None
    allergies: str | None = Field(default=None, min_length=1, max_length=200)
    conditions: str | None = Field(default=None, min_length=1, max_length=200)
