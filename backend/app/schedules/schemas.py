"""Request and response bodies for schedules, calendar and stats (step 12)."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schedules.models import TITLE_MAX

ScheduleTypeName = Literal["walk", "vet", "grooming", "health", "other"]
StatusName = Literal["planned", "done", "skipped"]
RRULE_HELP = (
    "반복 규칙(RRULE). 예: `FREQ=WEEKLY;BYDAY=SA`, `FREQ=MONTHLY`. "
    "FREQ·INTERVAL·BYDAY·COUNT·UNTIL만 쓸 수 있다. 시작 시각은 `starts_at`을 따른다"
)


class ScheduleCreate(BaseModel):
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    type: ScheduleTypeName
    starts_at: datetime = Field(description="시간대 포함 ISO 시각. 한국 시간(+09:00) 권장")
    all_day: bool = Field(default=False, description="true면 시각 없이 날짜만 (시각은 무시)")
    rrule: str | None = Field(default=None, max_length=200, description=RRULE_HELP)
    reminder_offset_minutes: int | None = Field(
        default=None, ge=0, le=60 * 24 * 30, description="알림을 몇 분 전에 줄지. 비우면 기본값"
    )


class ScheduleUpdate(BaseModel):
    """시리즈 전체 수정. 시작·반복·종일을 바꾸면 아직 예정인 회차가 새로 만들어진다."""

    title: str | None = Field(default=None, min_length=1, max_length=TITLE_MAX)
    type: ScheduleTypeName | None = None
    starts_at: datetime | None = None
    all_day: bool | None = None
    rrule: str | None = Field(default=None, max_length=200, description=RRULE_HELP)
    clear_rrule: bool = Field(default=False, description="true면 반복을 없애고 한 번만")
    reminder_offset_minutes: int | None = Field(default=None, ge=0, le=60 * 24 * 30)


class ScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    type: ScheduleTypeName
    starts_at: datetime
    all_day: bool
    rrule: str | None
    rrule_text: str | None = Field(description='사람이 읽는 반복 설명. 예: "매월 10일"')
    reminder_offset_minutes: int | None
    generated_until: date


class OccurrenceOut(BaseModel):
    id: uuid.UUID
    schedule_id: uuid.UUID
    title: str
    type: ScheduleTypeName
    starts_at: datetime
    local_date: date
    all_day: bool
    status: StatusName
    activity_id: uuid.UUID | None
    repeat_text: str | None


class OccurrenceUpdate(BaseModel):
    scope: Literal["this", "this_and_following"] = "this"
    starts_at: datetime | None = None
    title: str | None = Field(default=None, min_length=1, max_length=TITLE_MAX)


class OccurrenceStatusBody(BaseModel):
    status: StatusName


class LinkActivityBody(BaseModel):
    activity_id: uuid.UUID


class CalendarActivity(BaseModel):
    id: uuid.UUID
    type: Literal["walk", "vet", "grooming", "other"]
    title: str
    time_of_day: str | None


class CalendarDay(BaseModel):
    date: date
    activities: list[CalendarActivity]
    occurrences: list[OccurrenceOut]


class CalendarOut(BaseModel):
    month: str
    days: list[CalendarDay] = Field(description="활동이나 일정이 있는 날만, 날짜순")


class StatsRange(BaseModel):
    start: date
    end: date


class StatsOut(BaseModel):
    range: StatsRange
    has_records: bool = Field(
        description="이 기간에 활동 기록이 하나라도 있는가. 없으면 0회가 아니라 기록 없음"
    )
    counts: dict[Literal["walk", "vet", "grooming"], int]
    days_without_records: int = Field(description="오늘까지 지난 날 중 활동 기록이 없는 날 수")


class TrendPoint(BaseModel):
    week_start: date
    count: int
