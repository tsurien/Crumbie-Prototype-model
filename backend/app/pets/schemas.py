"""Request and response models for /api/v1/pets (the API contract)."""

import uuid
from datetime import date
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.pets.age import MAX_MONTHS, MAX_YEARS, AgeUnit
from app.pets.models import NAME_MAX_LENGTH, Species

PetName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX_LENGTH)
]


def _check_age_range(value: int | None, unit: AgeUnit | None) -> None:
    if value is None or unit is None:
        return
    limit = MAX_YEARS if unit == AgeUnit.YEAR else MAX_MONTHS
    if value > limit:
        label = "세" if unit == AgeUnit.YEAR else "개월"
        raise ValueError(f"나이는 0~{limit}{label} 사이로 입력해 주세요.")


class PetCreate(BaseModel):
    name: PetName
    species: Species
    age_value: int = Field(ge=0)
    age_unit: AgeUnit
    birth_date: date | None = None
    adoption_date: date | None = None

    @model_validator(mode="after")
    def _age_range(self) -> Self:
        _check_age_range(self.age_value, self.age_unit)
        return self


class PetUpdate(BaseModel):
    """Only the fields sent are changed. Send `"birth_date": null` to remove the birth date."""

    name: PetName | None = None
    species: Species | None = None
    age_value: int | None = Field(default=None, ge=0)
    age_unit: AgeUnit | None = None
    birth_date: date | None = None
    adoption_date: date | None = None

    @model_validator(mode="after")
    def _rules(self) -> Self:
        if (self.age_value is None) != (self.age_unit is None):
            raise ValueError("나이를 바꿀 때는 age_value와 age_unit을 함께 보내 주세요.")
        for field in ("name", "species"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field}은(는) 비울 수 없어요.")
        _check_age_range(self.age_value, self.age_unit)
        return self


class DisplayAgeOut(BaseModel):
    value: int
    unit: AgeUnit
    text: str = Field(description="화면 표시용 나이. 예: '3살', '약 5개월'")


class PetOut(BaseModel):
    id: uuid.UUID
    name: str
    species: Species
    age_value: int
    age_unit: AgeUnit
    age_reference_date: date = Field(description="나이를 입력한 날짜 (Asia/Seoul)")
    birth_date: date | None
    adoption_date: date | None
    display_age: DisplayAgeOut = Field(description="오늘(Asia/Seoul) 기준으로 계산한 나이")
    profile_photo_url: str | None = Field(default=None, description="7단계에서 제공")


class PetList(BaseModel):
    items: list[PetOut]
