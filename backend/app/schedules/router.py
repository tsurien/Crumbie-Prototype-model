"""Schedules, calendar and stats (step 12): /api/v1/pets/{pet_id}/..."""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core import idempotency
from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, ErrorResponse
from app.core.idempotency import idempotency_header
from app.core.security import CurrentPrincipal
from app.core.timeutil import Now, Today
from app.pets.service import get_pet
from app.schedules import service
from app.schedules.schemas import (
    CalendarOut,
    LinkActivityBody,
    OccurrenceOut,
    OccurrenceStatusBody,
    OccurrenceUpdate,
    ScheduleCreate,
    ScheduleOut,
    ScheduleUpdate,
    StatsOut,
    TrendPoint,
)

DbSession = Annotated[Session, Depends(get_db)]
IdempotencyKey = Annotated[str, Depends(idempotency_header)]
router = APIRouter(
    prefix="/api/v1/pets/{pet_id}",
    tags=["schedules"],
    responses={
        **ERROR_RESPONSES,
        401: {"model": ErrorResponse, "description": "로그인 필요"},
        404: {"model": ErrorResponse, "description": "없거나 다른 사용자의 데이터"},
    },
)


@router.post("/schedules", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
def create_schedule(
    pet_id: uuid.UUID,
    body: ScheduleCreate,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
    now: Now,
    key: IdempotencyKey,
    response: Response,
) -> ScheduleOut:
    """일정 등록. `rrule`을 주면 반복 일정이고, 앞으로 90일 치 회차가 만들어진다.

    매월 29~31일 규칙은 날짜가 없는 달에 그 달의 마지막 날로 잡는다.
    `Idempotency-Key` 필수. 같은 키로 다시 보내도 일정이 두 번 생기지 않는다.
    """
    get_pet(db, p.user_id, pet_id)
    req_hash = idempotency.request_hash("schedule", str(pet_id), body.model_dump(mode="json"))
    try:
        claim = idempotency.begin(db, p.user_id, key, req_hash, now)
    except idempotency.Replay as replay:
        row = service.get_schedule(db, p.user_id, pet_id, uuid.UUID(replay.body["schedule_id"]))
        response.headers["Idempotent-Replayed"] = "true"
        return service.schedule_out(row)
    try:
        row = service.create_schedule(db, p.user_id, pet_id, body, today)
        idempotency.complete(db, claim, 201, {"schedule_id": str(row.id)})
        db.commit()
    except Exception:
        db.rollback()
        idempotency.abandon(db, claim)
        raise
    return service.schedule_out(row)


@router.get("/schedules/{schedule_id}", response_model=ScheduleOut)
def get_schedule(
    pet_id: uuid.UUID, schedule_id: uuid.UUID, p: CurrentPrincipal, db: DbSession
) -> ScheduleOut:
    return service.schedule_out(service.get_schedule(db, p.user_id, pet_id, schedule_id))


@router.patch("/schedules/{schedule_id}", response_model=ScheduleOut)
def update_schedule(
    pet_id: uuid.UUID,
    schedule_id: uuid.UUID,
    body: ScheduleUpdate,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
) -> ScheduleOut:
    """시리즈 전체 수정. 시작·반복을 바꾸면 예정인 회차는 새로 만들어지고 끝난 회차는 남는다."""
    row = service.update_schedule(db, p.user_id, pet_id, schedule_id, body, today)
    db.commit()
    return service.schedule_out(row)


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(
    pet_id: uuid.UUID, schedule_id: uuid.UUID, p: CurrentPrincipal, db: DbSession
) -> Response:
    """시리즈 전체와 회차를 지운다. 연결된 활동은 그대로 남는다."""
    service.delete_schedule(db, p.user_id, pet_id, schedule_id)
    db.commit()
    return Response(status_code=204)


@router.patch("/occurrences/{occurrence_id}", response_model=OccurrenceOut)
def update_occurrence(
    pet_id: uuid.UUID,
    occurrence_id: uuid.UUID,
    body: OccurrenceUpdate,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
) -> OccurrenceOut:
    """한 회차만(`this`) 또는 이 회차부터 뒤(`this_and_following`) 시간·제목을 바꾼다.

    `this_and_following`은 시리즈를 둘로 나눈다.
    응답은 바뀐 첫 회차이고 `schedule_id`가 새 시리즈다.
    """
    occ, schedule = service.update_occurrence(db, p.user_id, pet_id, occurrence_id, body, today)
    db.commit()
    return service.occurrence_out(occ, schedule)


@router.put("/occurrences/{occurrence_id}/status", response_model=OccurrenceOut)
def set_status(
    pet_id: uuid.UUID,
    occurrence_id: uuid.UUID,
    body: OccurrenceStatusBody,
    p: CurrentPrincipal,
    db: DbSession,
) -> OccurrenceOut:
    """완료·건너뜀·예정 표시. 활동이 새로 생기거나 통계가 바뀌지 않는다."""
    occ, schedule = service.set_status(db, p.user_id, pet_id, occurrence_id, body.status)
    db.commit()
    return service.occurrence_out(occ, schedule)


@router.put("/occurrences/{occurrence_id}/activity", response_model=OccurrenceOut)
def link_activity(
    pet_id: uuid.UUID,
    occurrence_id: uuid.UUID,
    body: LinkActivityBody,
    p: CurrentPrincipal,
    db: DbSession,
) -> OccurrenceOut:
    """완료한 회차에 이미 있는 활동을 연결한다 (선택)."""
    occ, schedule = service.link_activity(db, p.user_id, pet_id, occurrence_id, body.activity_id)
    db.commit()
    return service.occurrence_out(occ, schedule)


@router.delete("/occurrences/{occurrence_id}/activity", response_model=OccurrenceOut)
def unlink_activity(
    pet_id: uuid.UUID, occurrence_id: uuid.UUID, p: CurrentPrincipal, db: DbSession
) -> OccurrenceOut:
    occ, schedule = service.unlink_activity(db, p.user_id, pet_id, occurrence_id)
    db.commit()
    return service.occurrence_out(occ, schedule)


@router.get("/calendar", response_model=CalendarOut)
def calendar(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
    month: Annotated[str, Query(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM")],
) -> CalendarOut:
    """한 달의 지난 활동과 일정 회차를 날짜별로 묶어 준다. 활동이나 일정이 있는 날만 나온다."""
    out = service.calendar_month(db, p.user_id, pet_id, month, today)
    db.commit()  # repeating schedules may have gained occurrences for this month
    return out


@router.get("/stats", response_model=StatsOut)
def stats(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
    period: Literal["week", "month"] = "week",
    date_: Annotated[date | None, Query(alias="date", description="기준일. 비우면 오늘")] = None,
) -> StatsOut:
    """산책·병원·미용 횟수. 주는 월요일에 시작한다. 기록이 없으면 `has_records=false`(0회가 아님).

    진료 기록, 건강 메모, 사진, 일정 완료는 세지 않는다.
    """
    return service.stats(db, p.user_id, pet_id, period, date_ or today, today)


@router.get("/stats/trend", response_model=list[TrendPoint])
def stats_trend(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
    type_: Annotated[Literal["walk", "vet", "grooming"], Query(alias="type")] = "walk",
    weeks: Annotated[int, Query(ge=1, le=26)] = 5,
    date_: Annotated[date | None, Query(alias="date", description="마지막 주에 들어갈 날")] = None,
) -> list[TrendPoint]:
    """최근 N주 동안 주별 횟수 (오래된 주부터)."""
    return service.trend(db, p.user_id, pet_id, type_, weeks, date_ or today)
