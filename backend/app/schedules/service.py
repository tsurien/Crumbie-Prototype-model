"""Schedules, occurrences, calendar and stats (step 12)."""

import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.activities.models import Activity, ActivityType
from app.core.errors import AppError
from app.core.security import get_owned_or_404
from app.pets.service import get_pet
from app.schedules import rules
from app.schedules.models import OccurrenceStatus, Schedule, ScheduleOccurrence
from app.schedules.schemas import (
    CalendarActivity,
    CalendarDay,
    CalendarOut,
    OccurrenceOut,
    OccurrenceUpdate,
    ScheduleCreate,
    ScheduleOut,
    ScheduleUpdate,
    StatsOut,
    StatsRange,
    TrendPoint,
)

TZ = "Asia/Seoul"
WINDOW_DAYS = 90  # occurrences are created this far ahead of today
MAX_AHEAD_DAYS = 400  # the calendar never creates occurrences further out than this
INSERT_BATCH = 500
NEVER = date(1900, 1, 1)  # generated_until before the first generation
STAT_TYPES = (ActivityType.WALK, ActivityType.VET, ActivityType.GROOMING)


# --- helpers --------------------------------------------------------------------------------


def _owned_schedule(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, schedule_id: uuid.UUID
) -> Schedule:
    row = get_owned_or_404(db, Schedule, schedule_id, user_id)
    if row.pet_id != pet_id:
        raise AppError(404, "not_found", "찾을 수 없어요.")
    return row


def _owned_occurrence(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, occurrence_id: uuid.UUID
) -> ScheduleOccurrence:
    row = get_owned_or_404(db, ScheduleOccurrence, occurrence_id, user_id)
    if row.pet_id != pet_id:
        raise AppError(404, "not_found", "찾을 수 없어요.")
    return row


def _local(moment: datetime) -> datetime:
    return rules.local_start(moment, TZ)


def schedule_out(row: Schedule) -> ScheduleOut:
    return ScheduleOut(
        id=row.id,
        title=row.title,
        type=row.type,  # type: ignore[arg-type]
        starts_at=row.starts_at,
        all_day=row.all_day,
        rrule=row.rrule,
        rrule_text=rules.describe(row.rrule, _local(row.starts_at)),
        reminder_offset_minutes=row.reminder_offset_minutes,
        generated_until=row.generated_until,
    )


def occurrence_out(occ: ScheduleOccurrence, schedule: Schedule) -> OccurrenceOut:
    return OccurrenceOut(
        id=occ.id,
        schedule_id=occ.schedule_id,
        title=occ.title_override or schedule.title,
        type=schedule.type,  # type: ignore[arg-type]
        starts_at=occ.starts_at,
        local_date=_local(occ.starts_at).date(),
        all_day=schedule.all_day,
        status=occ.status,  # type: ignore[arg-type]
        activity_id=occ.activity_id,
        repeat_text=rules.describe(schedule.rrule, _local(schedule.starts_at)),
    )


def _normalized_start(starts_at: datetime, all_day: bool) -> datetime:
    """Stored in UTC. All-day schedules start at local midnight."""
    local = starts_at.astimezone(rules.ZoneInfo(TZ)) if starts_at.tzinfo else starts_at
    local = local.replace(tzinfo=None)
    if all_day:
        local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return rules.to_aware(local.replace(second=0, microsecond=0), TZ).astimezone(UTC)


def _check_rrule(rrule: str | None) -> str | None:
    return rules.normalize(rrule) if rrule else None


# --- generation -----------------------------------------------------------------------------


def generate(db: Session, schedule: Schedule, until: date, today: date) -> int:
    """Create missing occurrences up to `until` (inclusive). Safe to repeat."""
    until = min(until, today + timedelta(days=MAX_AHEAD_DAYS))
    start_local = _local(schedule.starts_at)
    fresh = schedule.generated_until == NEVER
    if schedule.rrule is None:
        if not fresh:
            return 0
        moments = [start_local]
        reached = start_local.date()
    else:
        if schedule.generated_until >= until:
            return 0
        window_from = (
            start_local
            if fresh
            else datetime.combine(schedule.generated_until + timedelta(days=1), time.min)
        )
        window_to = datetime.combine(until, time.max)
        moments = rules.occurrences(schedule.rrule, start_local, window_from, window_to)
        reached = until
    rows = [
        {
            "id": uuid.uuid4(),
            "schedule_id": schedule.id,
            "user_id": schedule.user_id,
            "pet_id": schedule.pet_id,
            "original_start": rules.to_aware(m, TZ),
            "starts_at": rules.to_aware(m, TZ),
            "status": OccurrenceStatus.PLANNED.value,
        }
        for m in moments
    ]
    for i in range(0, len(rows), INSERT_BATCH):
        db.execute(
            insert(ScheduleOccurrence)
            .values(rows[i : i + INSERT_BATCH])
            .on_conflict_do_nothing(index_elements=["schedule_id", "original_start"])
        )
    schedule.generated_until = reached
    db.flush()
    return len(rows)


def _regenerate(db: Session, schedule: Schedule, today: date) -> None:
    """Drop the occurrences that are still planned and create them again from the new rule."""
    db.execute(
        delete(ScheduleOccurrence).where(
            ScheduleOccurrence.schedule_id == schedule.id,
            ScheduleOccurrence.status == OccurrenceStatus.PLANNED.value,
        )
    )
    schedule.generated_until = NEVER
    generate(db, schedule, today + timedelta(days=WINDOW_DAYS), today)


# --- schedules ------------------------------------------------------------------------------


def create_schedule(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    body: ScheduleCreate,
    today: date,
    source_message_id: uuid.UUID | None = None,
) -> Schedule:
    get_pet(db, user_id, pet_id)
    schedule = Schedule(
        user_id=user_id,
        pet_id=pet_id,
        title=body.title.strip(),
        type=body.type,
        starts_at=_normalized_start(body.starts_at, body.all_day),
        all_day=body.all_day,
        rrule=_check_rrule(body.rrule),
        timezone=TZ,
        reminder_offset_minutes=body.reminder_offset_minutes,
        generated_until=NEVER,
        source_message_id=source_message_id,
    )
    db.add(schedule)
    db.flush()
    generate(db, schedule, today + timedelta(days=WINDOW_DAYS), today)
    return schedule


def get_schedule(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, schedule_id: uuid.UUID
) -> Schedule:
    return _owned_schedule(db, user_id, pet_id, schedule_id)


def update_schedule(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    schedule_id: uuid.UUID,
    body: ScheduleUpdate,
    today: date,
) -> Schedule:
    row = _owned_schedule(db, user_id, pet_id, schedule_id)
    data = body.model_dump(exclude_unset=True)
    shape_changed = False
    if "title" in data and data["title"] is not None:
        row.title = data["title"].strip()
    if "type" in data and data["type"] is not None:
        row.type = data["type"]
    if "reminder_offset_minutes" in data:
        row.reminder_offset_minutes = data["reminder_offset_minutes"]
    all_day = data.get("all_day")
    if all_day is not None and all_day != row.all_day:
        row.all_day, shape_changed = all_day, True
    if data.get("starts_at") is not None or shape_changed:
        moment = data.get("starts_at") or row.starts_at
        row.starts_at = _normalized_start(moment, row.all_day)
        shape_changed = True
    if data.get("clear_rrule"):
        row.rrule, shape_changed = None, True
    elif data.get("rrule") is not None:
        row.rrule, shape_changed = _check_rrule(data["rrule"]), True
    if shape_changed:
        _regenerate(db, row, today)
    db.flush()
    db.refresh(row)
    return row


def delete_schedule(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, schedule_id: uuid.UUID
) -> None:
    """Deletes the whole series and its occurrences. Linked activities stay (SET NULL)."""
    db.delete(_owned_schedule(db, user_id, pet_id, schedule_id))
    db.flush()


# --- occurrences ----------------------------------------------------------------------------


def get_occurrence(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, occurrence_id: uuid.UUID
) -> tuple[ScheduleOccurrence, Schedule]:
    occ = _owned_occurrence(db, user_id, pet_id, occurrence_id)
    return occ, db.get(Schedule, occ.schedule_id)  # type: ignore[return-value]


def update_occurrence(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    occurrence_id: uuid.UUID,
    body: OccurrenceUpdate,
    today: date,
) -> tuple[ScheduleOccurrence, Schedule]:
    occ, schedule = get_occurrence(db, user_id, pet_id, occurrence_id)
    if body.starts_at is None and body.title is None:
        raise AppError(422, "nothing_to_change", "바꿀 내용을 보내 주세요.")
    new_start = _normalized_start(body.starts_at, schedule.all_day) if body.starts_at else None
    if body.scope == "this" or schedule.rrule is None:
        if new_start is not None:
            occ.starts_at = new_start
        if body.title is not None:
            occ.title_override = body.title.strip()
        db.flush()
        return occ, schedule
    if occ.status != OccurrenceStatus.PLANNED.value:
        raise AppError(409, "occurrence_not_planned", "이미 끝난 회차부터는 나눌 수 없어요.")
    new_schedule = _split_series(db, occ, schedule, new_start, body.title, today)
    first = db.scalar(
        select(ScheduleOccurrence)
        .where(ScheduleOccurrence.schedule_id == new_schedule.id)
        .order_by(ScheduleOccurrence.starts_at)
        .limit(1)
    )
    assert first is not None  # noqa: S101 (the series starts at this occurrence)
    return first, new_schedule


def _split_series(
    db: Session,
    occ: ScheduleOccurrence,
    schedule: Schedule,
    new_start: datetime | None,
    title: str | None,
    today: date,
) -> Schedule:
    """ "This and following": the old series ends before this occurrence, a new one starts here."""
    old_start = _local(schedule.starts_at)
    here_original = _local(occ.original_start)
    rrule = schedule.rrule
    assert rrule is not None  # noqa: S101
    before = rules.count_before(rrule, old_start, here_original)
    total = rules.has_count(rrule)
    new_rrule = rrule if total is None else rules.with_count(rrule, max(total - before, 1))
    here_start = new_start or occ.starts_at
    new_schedule = Schedule(
        user_id=schedule.user_id,
        pet_id=schedule.pet_id,
        title=(title or occ.title_override or schedule.title).strip(),
        type=schedule.type,
        starts_at=here_start,
        all_day=schedule.all_day,
        rrule=new_rrule,
        timezone=schedule.timezone,
        reminder_offset_minutes=schedule.reminder_offset_minutes,
        generated_until=NEVER,
    )
    db.add(new_schedule)
    db.flush()
    # Old series: remove this and later planned occurrences, then end the rule before this one.
    db.execute(
        delete(ScheduleOccurrence).where(
            ScheduleOccurrence.schedule_id == schedule.id,
            ScheduleOccurrence.original_start >= occ.original_start,
            ScheduleOccurrence.status == OccurrenceStatus.PLANNED.value,
        )
    )
    if before == 0:
        db.delete(schedule)
    else:
        schedule.rrule = rules.with_until(rrule, here_original - timedelta(seconds=1))
    db.flush()
    generate(db, new_schedule, today + timedelta(days=WINDOW_DAYS), today)
    return new_schedule


def set_status(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    occurrence_id: uuid.UUID,
    status: str,
) -> tuple[ScheduleOccurrence, Schedule]:
    """Status only. No activity is created and stats do not change (FR-054, FR-056)."""
    occ, schedule = get_occurrence(db, user_id, pet_id, occurrence_id)
    occ.status = status
    if status == OccurrenceStatus.PLANNED.value:
        occ.activity_id = None
    db.flush()
    return occ, schedule


def link_activity(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    occurrence_id: uuid.UUID,
    activity_id: uuid.UUID,
) -> tuple[ScheduleOccurrence, Schedule]:
    occ, schedule = get_occurrence(db, user_id, pet_id, occurrence_id)
    if occ.status != OccurrenceStatus.DONE.value:
        raise AppError(409, "occurrence_not_done", "완료한 일정에만 활동을 연결할 수 있어요.")
    activity = get_owned_or_404(db, Activity, activity_id, user_id)
    if activity.pet_id != pet_id:
        raise AppError(404, "not_found", "찾을 수 없어요.")
    occ.activity_id = activity.id
    db.flush()
    return occ, schedule


def unlink_activity(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, occurrence_id: uuid.UUID
) -> tuple[ScheduleOccurrence, Schedule]:
    occ, schedule = get_occurrence(db, user_id, pet_id, occurrence_id)
    occ.activity_id = None
    db.flush()
    return occ, schedule


# --- calendar -------------------------------------------------------------------------------


def calendar_month(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, month: str, today: date
) -> CalendarOut:
    """Past activities and (planned or finished) schedule occurrences, grouped by local day."""
    get_pet(db, user_id, pet_id)
    try:
        first = date.fromisoformat(f"{month}-01")
    except ValueError as exc:
        raise AppError(422, "invalid_month", "달은 YYYY-MM 형식으로 보내 주세요.") from exc
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    for schedule in db.scalars(
        select(Schedule).where(
            Schedule.user_id == user_id, Schedule.pet_id == pet_id, Schedule.rrule.is_not(None)
        )
    ):
        generate(db, schedule, last, today)
    start, end = rules.day_start(first, TZ), rules.day_start(last + timedelta(days=1), TZ)
    days: dict[date, CalendarDay] = {}

    def day(d: date) -> CalendarDay:
        return days.setdefault(d, CalendarDay(date=d, activities=[], occurrences=[]))

    activities = db.scalars(
        select(Activity)
        .where(
            Activity.user_id == user_id,
            Activity.pet_id == pet_id,
            Activity.occurred_on >= first,
            Activity.occurred_on <= last,
        )
        .order_by(Activity.occurred_on, Activity.id)
    )
    for a in activities:
        day(a.occurred_on).activities.append(
            CalendarActivity(
                id=a.id,
                type=a.type,  # type: ignore[arg-type]
                title=a.title,
                time_of_day=a.time_of_day,
            )
        )
    rows = db.execute(
        select(ScheduleOccurrence, Schedule)
        .join(Schedule, Schedule.id == ScheduleOccurrence.schedule_id)
        .where(
            ScheduleOccurrence.user_id == user_id,
            ScheduleOccurrence.pet_id == pet_id,
            ScheduleOccurrence.starts_at >= start,
            ScheduleOccurrence.starts_at < end,
        )
        .order_by(ScheduleOccurrence.starts_at, ScheduleOccurrence.id)
    )
    for occ, schedule in rows:
        out = occurrence_out(occ, schedule)
        day(out.local_date).occurrences.append(out)
    return CalendarOut(month=month, days=[days[d] for d in sorted(days)])


# --- stats ----------------------------------------------------------------------------------
# Only walk, vet and grooming activities are counted. Medical records, health notes, photos and
# schedule occurrences are never part of these queries (FR-056, DOMAIN_MODEL "통계 대상").


def _period(period: str, anchor: date) -> tuple[date, date]:
    if period == "month":
        start = anchor.replace(day=1)
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return start, end
    start = anchor - timedelta(days=anchor.weekday())  # weeks start on Monday (S12-03)
    return start, start + timedelta(days=6)


def stats(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, period: str, anchor: date, today: date
) -> StatsOut:
    get_pet(db, user_id, pet_id)
    start, end = _period(period, anchor)
    base = (
        Activity.user_id == user_id,
        Activity.pet_id == pet_id,
        Activity.occurred_on >= start,
        Activity.occurred_on <= end,
    )
    counted = dict(
        db.execute(
            select(Activity.type, func.count())
            .where(*base, Activity.type.in_([t.value for t in STAT_TYPES]))
            .group_by(Activity.type)
        ).all()
    )
    recorded_days = set(db.scalars(select(Activity.occurred_on).where(*base).distinct()))
    until = min(end, today)
    span = (until - start).days + 1 if until >= start else 0
    missing = sum(1 for i in range(span) if (start + timedelta(days=i)) not in recorded_days)
    return StatsOut(
        range=StatsRange(start=start, end=end),
        has_records=bool(recorded_days),
        counts={t.value: int(counted.get(t.value, 0)) for t in STAT_TYPES},  # type: ignore[misc]
        days_without_records=missing,
    )


def trend(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    activity_type: str,
    weeks: int,
    anchor: date,
) -> list[TrendPoint]:
    get_pet(db, user_id, pet_id)
    last_start, _ = _period("week", anchor)
    first_start = last_start - timedelta(weeks=weeks - 1)
    rows = db.scalars(
        select(Activity.occurred_on).where(
            Activity.user_id == user_id,
            Activity.pet_id == pet_id,
            Activity.type == activity_type,
            Activity.occurred_on >= first_start,
            Activity.occurred_on <= last_start + timedelta(days=6),
        )
    )
    buckets: dict[date, int] = {first_start + timedelta(weeks=i): 0 for i in range(weeks)}
    for d in rows:
        buckets[d - timedelta(days=d.weekday())] += 1
    return [TrendPoint(week_start=k, count=v) for k, v in buckets.items()]
