"""Activity rules (FR-024~026, NFR-011). Other domains call these functions, never the models.

The chatbot's record handler saves through `create_activity()` (ARCHITECTURE.md 3장).
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.activities.models import (
    ACTIVITY_LABEL,
    TAG_MAX,
    TAGS_PER_ACTIVITY,
    Activity,
    ActivityTag,
    ActivityType,
    DateSource,
    InputSource,
    TagOrigin,
)
from app.activities.schemas import ActivityList, ActivityOut, ActivityUpdate, clean_tags
from app.core.dates_ko import TimeOfDay
from app.core.errors import AppError, ErrorDetail
from app.core.pagination import decode_cursor, encode_cursor
from app.core.security import get_owned_or_404
from app.pets import service as pets_service
from app.photos.models import Photo


@dataclass
class NewActivity:
    user_id: uuid.UUID
    pet_id: uuid.UUID
    type: ActivityType
    occurred_on: date
    date_source: DateSource
    posted_at: datetime
    input_source: InputSource = InputSource.TEXT
    title: str = ""
    description: str = ""
    raw_text: str = ""
    time_of_day: TimeOfDay | None = None
    occurred_at: datetime | None = None
    tags: list[str] = field(default_factory=list)
    source_message_id: uuid.UUID | None = None
    item_index: int | None = None


def future_date_error(field_name: str = "occurred_on") -> AppError:
    message = "활동일은 오늘(한국 시간)보다 늦을 수 없어요."
    return AppError(
        422,
        "activity_date_in_future",
        message,
        [ErrorDetail(field=field_name, message=message, type="activity_date_in_future")],
    )


def default_title(activity_type: ActivityType) -> str:
    return ACTIVITY_LABEL[activity_type]


def _usable_tags(tags: list[str]) -> list[str]:
    return [t for t in clean_tags(tags) if len(t) <= TAG_MAX][:TAGS_PER_ACTIVITY]


def create_activity(db: Session, data: NewActivity, today: date) -> Activity:
    """Validate and add (flush, no commit): the caller owns the transaction."""
    if data.occurred_on > today:
        raise future_date_error()
    pets_service.get_pet(db, data.user_id, data.pet_id)  # single pet of this account
    activity = Activity(
        user_id=data.user_id,
        pet_id=data.pet_id,
        type=data.type,
        title=(data.title.strip() or default_title(data.type))[:60],
        description=data.description.strip()[:1000],
        raw_text=data.raw_text[:2000],
        occurred_on=data.occurred_on,
        date_source=data.date_source,
        time_of_day=data.time_of_day,
        occurred_at=data.occurred_at,
        posted_at=data.posted_at,
        input_source=data.input_source,
        source_message_id=data.source_message_id,
        item_index=data.item_index,
    )
    activity.tags = [
        ActivityTag(user_id=data.user_id, tag=tag, origin=TagOrigin.AUTO)
        for tag in _usable_tags(data.tags)
    ]
    db.add(activity)
    db.flush()
    return activity


def _photo_ids(db: Session, activity_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[uuid.UUID]]:
    """Album photos linked to the activities, oldest upload first (step 7, FR-065)."""
    found: dict[uuid.UUID, list[uuid.UUID]] = {i: [] for i in activity_ids}
    if activity_ids:
        rows = db.execute(
            select(Photo.activity_id, Photo.id)
            .where(Photo.activity_id.in_(activity_ids))
            .order_by(Photo.created_at, Photo.id)
        )
        for activity_id, photo_id in rows:
            found[activity_id].append(photo_id)
    return found


def to_outs(db: Session, activities: list[Activity]) -> list[ActivityOut]:
    photo_ids = _photo_ids(db, [a.id for a in activities])
    return [
        ActivityOut(
            id=a.id,
            pet_id=a.pet_id,
            type=ActivityType(a.type),
            title=a.title,
            description=a.description,
            occurred_on=a.occurred_on,
            date_source=DateSource(a.date_source),
            time_of_day=TimeOfDay(a.time_of_day) if a.time_of_day else None,
            occurred_at=a.occurred_at,
            posted_at=a.posted_at,
            input_source=InputSource(a.input_source),
            tags=[t.tag for t in a.tags],
            photo_ids=photo_ids[a.id],
            source_message_id=a.source_message_id,
            created_at=a.created_at,
            updated_at=a.updated_at,
        )
        for a in activities
    ]


def to_out(db: Session, activity: Activity) -> ActivityOut:
    return to_outs(db, [activity])[0]


def change_activity_date(db: Session, activity: Activity, new_date: date) -> None:
    """The user moved the day: the source becomes `user` and the old clock time is dropped."""
    activity.occurred_on = new_date
    activity.date_source = DateSource.USER
    activity.occurred_at = None  # the old clock time belonged to the old day


def _owned_pet(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID) -> None:
    pets_service.get_pet(db, user_id, pet_id)  # 404 for another user's pet


def get_activity(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, activity_id: uuid.UUID
) -> Activity:
    _owned_pet(db, user_id, pet_id)
    activity = get_owned_or_404(db, Activity, activity_id, user_id)
    if activity.pet_id != pet_id:
        raise AppError(404, "not_found", "찾을 수 없어요.")
    return activity


def list_activities(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    *,
    date_from: date | None,
    date_to: date | None,
    activity_type: ActivityType | None,
    limit: int,
    cursor: str | None,
) -> ActivityList:
    """Newest activity day first, then newest created first."""
    _owned_pet(db, user_id, pet_id)
    if date_from and date_to and date_from > date_to:
        raise AppError(400, "invalid_date_range", "시작일이 종료일보다 늦어요.")
    query = select(Activity).where(Activity.user_id == user_id, Activity.pet_id == pet_id)
    if date_from:
        query = query.where(Activity.occurred_on >= date_from)
    if date_to:
        query = query.where(Activity.occurred_on <= date_to)
    if activity_type:
        query = query.where(Activity.type == activity_type)
    if cursor:
        day_raw, id_raw = decode_cursor(cursor, 2)
        try:
            day, last_id = date.fromisoformat(day_raw), uuid.UUID(id_raw)
        except ValueError as exc:
            raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
        query = query.where(
            or_(
                Activity.occurred_on < day,
                and_(Activity.occurred_on == day, Activity.id < last_id),
            )
        )
    rows = list(
        db.scalars(query.order_by(Activity.occurred_on.desc(), Activity.id.desc()).limit(limit + 1))
    )
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = encode_cursor(rows[-1].occurred_on.isoformat(), rows[-1].id)
    return ActivityList(items=to_outs(db, rows), next_cursor=next_cursor)


def update_activity(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    activity_id: uuid.UUID,
    data: ActivityUpdate,
    today: date,
) -> Activity:
    activity = get_activity(db, user_id, pet_id, activity_id)
    sent = data.model_fields_set
    if data.type is not None:
        activity.type = data.type
    if data.title is not None:
        activity.title = data.title
    if data.description is not None:
        activity.description = data.description
    if data.occurred_on is not None and data.occurred_on != activity.occurred_on:
        if data.occurred_on > today:
            raise future_date_error()
        change_activity_date(db, activity, data.occurred_on)
        if data.update_linked_photos:  # FR-021: only when the user said so
            for photo in db.scalars(select(Photo).where(Photo.activity_id == activity.id)):
                photo.activity_date = data.occurred_on
                photo.activity_date_source = DateSource.USER
    if "time_of_day" in sent:
        activity.time_of_day = data.time_of_day
        if data.time_of_day is None:
            activity.occurred_at = None
    if data.tags is not None:
        kept = {t.tag: t for t in activity.tags}
        activity.tags = [
            kept.get(tag) or ActivityTag(user_id=user_id, tag=tag, origin=TagOrigin.MANUAL)
            for tag in data.tags
        ]
    db.flush()
    db.commit()
    db.refresh(activity)
    return activity


def delete_activity(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, activity_id: uuid.UUID
) -> None:
    activity = get_activity(db, user_id, pet_id, activity_id)
    db.delete(activity)
    db.commit()
