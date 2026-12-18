"""Weights, health notes and medical visits (step 9: FR-013, FR-028, FR-029, FR-031~FR-035)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.care.models import HealthNote, HealthProfile, MedicalVisit, WeightMeasurement, WeightSource
from app.care.schemas import HealthProfileBody, NoteUpdate, VisitUpdate, WeightUpdate
from app.core.errors import AppError
from app.core.pagination import decode_cursor, encode_cursor
from app.core.security import get_owned_or_404
from app.pets.service import get_pet


def _check_not_future(day: date, today: date) -> None:
    if day > today:
        raise AppError(422, "future_date", "앞으로의 날짜는 기록할 수 없어요.")


def _page(
    db: Session,
    model: Any,
    date_col: Any,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    *,
    date_from: date | None,
    date_to: date | None,
    limit: int,
    cursor: str | None,
    extra: list[Any] | None = None,
) -> tuple[list[Any], str | None]:
    """Newest first, ties broken by id. Cursor = (date, id) of the last row."""
    get_pet(db, user_id, pet_id)
    query = select(model).where(model.user_id == user_id, model.pet_id == pet_id)
    for clause in extra or []:
        query = query.where(clause)
    if date_from:
        query = query.where(date_col >= date_from)
    if date_to:
        query = query.where(date_col <= date_to)
    if cursor:
        day, row_id = decode_cursor(cursor, 2)
        try:
            last_day, last_id = date.fromisoformat(day), uuid.UUID(row_id)
        except ValueError as exc:
            raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
        query = query.where(
            or_(date_col < last_day, and_(date_col == last_day, model.id < last_id))
        )
    rows = list(db.scalars(query.order_by(date_col.desc(), model.id.desc()).limit(limit + 1)))
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        next_cursor = encode_cursor(getattr(last, date_col.key), last.id)
    return rows, next_cursor


# --- weights --------------------------------------------------------------------------------


def add_weight(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    *,
    measured_on: date,
    weight_kg: Decimal,
    source: WeightSource,
    today: date,
    source_message_id: uuid.UUID | None = None,
    raw_text: str = "",
    medical_visit_id: uuid.UUID | None = None,
) -> WeightMeasurement:
    """One weight per pet per day: a new value for a day overwrites that day (DECISIONS S9-10)."""
    _check_not_future(measured_on, today)
    same_day = _same_day_weights(db, pet_id, measured_on)
    row = same_day[0] if same_day else None
    for extra in same_day[1:]:
        db.delete(extra)
    if row is None:
        row = WeightMeasurement(user_id=user_id, pet_id=pet_id, measured_on=measured_on)
        db.add(row)
    row.weight_kg = weight_kg
    row.source = source.value
    row.source_message_id = source_message_id
    row.raw_text = raw_text[:500]
    row.medical_visit_id = medical_visit_id
    db.flush()
    return row


def _same_day_weights(
    db: Session, pet_id: uuid.UUID, day: date, exclude: uuid.UUID | None = None
) -> list[WeightMeasurement]:
    query = select(WeightMeasurement).where(
        WeightMeasurement.pet_id == pet_id, WeightMeasurement.measured_on == day
    )
    if exclude is not None:
        query = query.where(WeightMeasurement.id != exclude)
    return list(db.scalars(query.order_by(WeightMeasurement.created_at.desc())))


def create_weight(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, today: date, **values: Any
) -> WeightMeasurement:
    get_pet(db, user_id, pet_id)
    return add_weight(
        db,
        user_id,
        pet_id,
        measured_on=values["measured_on"] or today,
        weight_kg=values["weight_kg"],
        source=WeightSource.MANUAL,
        today=today,
    )


def list_weights(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, **kw: Any
) -> tuple[list[WeightMeasurement], str | None]:
    return _page(db, WeightMeasurement, WeightMeasurement.measured_on, user_id, pet_id, **kw)


def update_weight(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    weight_id: uuid.UUID,
    body: WeightUpdate,
    today: date,
) -> WeightMeasurement:
    row = _owned(db, WeightMeasurement, weight_id, user_id, pet_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("measured_on") is not None:
        _check_not_future(data["measured_on"], today)
        for other in _same_day_weights(db, pet_id, data["measured_on"], exclude=row.id):
            db.delete(other)  # moving onto a day that has a value overwrites it
        row.measured_on = data["measured_on"]
    if data.get("weight_kg") is not None:
        row.weight_kg = data["weight_kg"]
    db.flush()
    db.refresh(row)
    return row


def delete_weight(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, weight_id: uuid.UUID) -> None:
    db.delete(_owned(db, WeightMeasurement, weight_id, user_id, pet_id))
    db.flush()


# --- health notes ---------------------------------------------------------------------------


def add_note(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    *,
    noted_on: date,
    kind: str,
    text: str,
    today: date,
    source_message_id: uuid.UUID | None = None,
    medical_visit_id: uuid.UUID | None = None,
) -> HealthNote:
    _check_not_future(noted_on, today)
    row = HealthNote(
        user_id=user_id,
        pet_id=pet_id,
        noted_on=noted_on,
        kind=kind,
        text=text.strip()[:500],
        source_message_id=source_message_id,
        medical_visit_id=medical_visit_id,
    )
    db.add(row)
    db.flush()
    return row


def create_note(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, today: date, **values: Any
) -> HealthNote:
    get_pet(db, user_id, pet_id)
    return add_note(
        db,
        user_id,
        pet_id,
        noted_on=values["noted_on"] or today,
        kind=values["kind"],
        text=values["text"],
        today=today,
    )


def list_notes(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, *, kind: str | None = None, **kw: Any
) -> tuple[list[HealthNote], str | None]:
    extra = [HealthNote.kind == kind] if kind else []
    return _page(db, HealthNote, HealthNote.noted_on, user_id, pet_id, extra=extra, **kw)


def update_note(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    note_id: uuid.UUID,
    body: NoteUpdate,
    today: date,
) -> HealthNote:
    row = _owned(db, HealthNote, note_id, user_id, pet_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("noted_on") is not None:
        _check_not_future(data["noted_on"], today)
        row.noted_on = data["noted_on"]
    for name in ("kind", "text"):
        if data.get(name) is not None:
            setattr(row, name, data[name])
    db.flush()
    db.refresh(row)
    return row


def delete_note(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, note_id: uuid.UUID) -> None:
    db.delete(_owned(db, HealthNote, note_id, user_id, pet_id))
    db.flush()


# --- medical visits -------------------------------------------------------------------------


def list_visits(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, **kw: Any
) -> tuple[list[MedicalVisit], str | None]:
    return _page(db, MedicalVisit, MedicalVisit.visited_on, user_id, pet_id, **kw)


def get_visit(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, visit_id: uuid.UUID
) -> MedicalVisit:
    return _owned(db, MedicalVisit, visit_id, user_id, pet_id)


def update_visit(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    visit_id: uuid.UUID,
    body: VisitUpdate,
    today: date,
) -> MedicalVisit:
    row = _owned(db, MedicalVisit, visit_id, user_id, pet_id)
    data = body.model_dump(exclude_unset=True, mode="json")
    if data.get("visited_on") is not None:
        day = date.fromisoformat(data["visited_on"])
        _check_not_future(day, today)
        row.visited_on = day
    for name in ("hospital_name", "kind", "summary", "items"):
        if data.get(name) is not None:
            setattr(row, name, data[name])
    db.flush()
    db.refresh(row)
    return row


def delete_visit(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, visit_id: uuid.UUID) -> None:
    """Weights and notes that came from the visit stay (FK SET NULL, FR-035)."""
    db.delete(_owned(db, MedicalVisit, visit_id, user_id, pet_id))
    db.flush()


def _owned[M](
    db: Session, model: type[M], row_id: uuid.UUID, user_id: uuid.UUID, pet_id: uuid.UUID
) -> M:
    row = get_owned_or_404(db, model, row_id, user_id)
    if row.pet_id != pet_id:  # type: ignore[attr-defined]
        raise AppError(404, "not_found", "찾을 수 없어요.")
    return row


def get_profile(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID) -> HealthProfileBody:
    """Everything is "not recorded" until the guardian saves something."""
    get_pet(db, user_id, pet_id)
    row = db.scalar(select(HealthProfile).where(HealthProfile.pet_id == pet_id))
    return (
        HealthProfileBody.model_validate(row, from_attributes=True) if row else HealthProfileBody()
    )


def save_profile(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, body: HealthProfileBody
) -> HealthProfileBody:
    get_pet(db, user_id, pet_id)
    row = db.scalar(select(HealthProfile).where(HealthProfile.pet_id == pet_id))
    if row is None:
        row = HealthProfile(user_id=user_id, pet_id=pet_id)
        db.add(row)
    row.neutered, row.allergies, row.conditions = body.neutered, body.allergies, body.conditions
    db.flush()
    return HealthProfileBody.model_validate(row, from_attributes=True)
