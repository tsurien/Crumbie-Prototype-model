"""Diary ownership, source selection, approval and independent photo storage."""

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.activities.models import ACTIVITY_LABEL, Activity
from app.ai import diary as diary_ai
from app.ai.errors import AIError
from app.ai.llm import LLMClient
from app.care.models import HealthNote, MedicalVisit, WeightMeasurement
from app.core.config import Settings
from app.core.errors import AppError
from app.core.models import utcnow
from app.core.pagination import decode_cursor, encode_cursor
from app.core.storage import StorageArea, StorageBackend, delete_quietly, new_key
from app.diaries.models import Diary, DiaryPhoto
from app.diaries.schemas import (
    DiaryApprove,
    DiaryCreate,
    DiaryCreateOut,
    DiaryList,
    DiaryOut,
    DiaryPendingList,
    DiaryPendingSummary,
    DiaryPhotoOut,
    DiarySummary,
    DiaryUpdate,
    Paragraph,
    PhotoCandidate,
)
from app.pets.service import get_pet
from app.photos.models import Photo
from app.photos.service import file_url

LARGE_COUNT = 50
LEASE = timedelta(minutes=15)
MAX_ATTEMPTS = 3


def _range(
    model: type, date_col: Any, user_id: uuid.UUID, pet_id: uuid.UUID, start: date, end: date
):
    return select(model).where(
        model.user_id == user_id, model.pet_id == pet_id, date_col >= start, date_col <= end
    )


def facts(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, start: date, end: date
) -> list[dict[str, str]]:
    """Only finalized personal records; pending medical drafts and RAG are never queried."""
    result: list[dict[str, str]] = []
    for row in db.scalars(_range(Activity, Activity.occurred_on, user_id, pet_id, start, end)):
        text = " ".join(
            part
            for part in (
                ACTIVITY_LABEL.get(row.type, ""),
                row.title,
                row.description,
                " ".join(t.tag for t in row.tags),
            )
            if part
        ).strip()
        result.append(
            {
                "type": "activity",
                "id": str(row.id),
                "date": row.occurred_on.isoformat(),
                "text": text,
            }
        )
    for row in db.scalars(_range(HealthNote, HealthNote.noted_on, user_id, pet_id, start, end)):
        result.append(
            {
                "type": "health_note",
                "id": str(row.id),
                "date": row.noted_on.isoformat(),
                "text": row.text,
            }
        )
    for row in db.scalars(
        _range(WeightMeasurement, WeightMeasurement.measured_on, user_id, pet_id, start, end)
    ):
        result.append(
            {
                "type": "weight",
                "id": str(row.id),
                "date": row.measured_on.isoformat(),
                "text": f"몸무게 {row.weight_kg}kg",
            }
        )
    for row in db.scalars(
        _range(MedicalVisit, MedicalVisit.visited_on, user_id, pet_id, start, end)
    ):
        item_text = " ".join(
            str(item.get(key) or "")
            for item in row.items
            if isinstance(item, dict)
            for key in ("name", "value", "note")
        ).strip()
        text = " ".join(
            part for part in (row.hospital_name, row.summary, item_text) if part
        ).strip()
        if text:
            result.append(
                {
                    "type": "medical_visit",
                    "id": str(row.id),
                    "date": row.visited_on.isoformat(),
                    "text": text,
                }
            )
    for row in db.scalars(_range(Photo, Photo.activity_date, user_id, pet_id, start, end)):
        text = " ".join(
            part for part in (row.comment, " ".join(t.tag for t in row.tags)) if part
        ).strip()
        result.append(
            {
                "type": "photo",
                "id": str(row.id),
                "date": row.activity_date.isoformat(),
                "text": text or "사진을 남겼어요.",
            }
        )
    return sorted(result, key=lambda fact: (fact["date"], fact["type"], fact["id"]))


def start(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, body: DiaryCreate) -> DiaryCreateOut:
    get_pet(db, user_id, pet_id)
    count = len(facts(db, user_id, pet_id, body.period_start, body.period_end))
    if count > LARGE_COUNT and not body.confirm_large_range:
        return DiaryCreateOut(status="range_confirm", record_count=count)
    diary = Diary(
        user_id=user_id,
        pet_id=pet_id,
        period_start=body.period_start,
        period_end=body.period_end,
        topic=body.topic.strip(),
        status="generating",
        title="",
        paragraphs=[],
        candidate_photo_ids=[],
        job_attempts=0,
    )
    db.add(diary)
    db.flush()
    return DiaryCreateOut(status="generating", diary_id=diary.id, record_count=count)


def owned(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, diary_id: uuid.UUID, *, lock: bool = False
) -> Diary:
    get_pet(db, user_id, pet_id)
    query = select(Diary).where(
        Diary.id == diary_id, Diary.user_id == user_id, Diary.pet_id == pet_id
    )
    if lock:
        query = query.with_for_update()
    row = db.scalar(query)
    if row is None:
        raise AppError(404, "not_found", "다이어리를 찾을 수 없어요.")
    return row


def diary_photos(db: Session, diary_id: uuid.UUID) -> list[DiaryPhoto]:
    return list(
        db.scalars(
            select(DiaryPhoto)
            .where(DiaryPhoto.diary_id == diary_id)
            .order_by(DiaryPhoto.position, DiaryPhoto.id)
        )
    )


def to_out(db: Session, settings: Settings, row: Diary, now: datetime) -> DiaryOut:
    photos = [
        DiaryPhotoOut(id=p.id, url=file_url(settings, p.storage_key, now), caption=p.caption)
        for p in diary_photos(db, row.id)
    ]
    candidates: list[PhotoCandidate] = []
    if row.status == "draft" and row.candidate_photo_ids:
        ids = [uuid.UUID(value) for value in row.candidate_photo_ids]
        found = {
            p.id: p
            for p in db.scalars(
                select(Photo).where(
                    Photo.id.in_(ids), Photo.user_id == row.user_id, Photo.pet_id == row.pet_id
                )
            )
        }
        candidates = [
            PhotoCandidate(
                id=found[i].id,
                url=file_url(settings, found[i].thumbnail_key, now),
                caption=found[i].comment,
                date=found[i].activity_date,
            )
            for i in ids
            if i in found
        ]
    return DiaryOut(
        id=row.id,
        status=row.status,
        title=row.title,
        period_start=row.period_start,
        period_end=row.period_end,
        topic=row.topic,
        paragraphs=row.paragraphs,
        photos=photos,
        candidates=candidates,
        failure_code=row.failure_code,
        created_at=row.created_at,
        approved_at=row.approved_at,
    )


def list_approved(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    limit: int,
    cursor: str | None,
    now: datetime,
) -> DiaryList:
    get_pet(db, user_id, pet_id)
    stmt = select(Diary).where(
        Diary.user_id == user_id, Diary.pet_id == pet_id, Diary.status == "approved"
    )
    if cursor:
        created_raw, id_raw = decode_cursor(cursor, 2)
        try:
            created, last = datetime.fromisoformat(created_raw), uuid.UUID(id_raw)
            if created.tzinfo is None:
                raise ValueError("timezone required")
        except ValueError as exc:
            raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
        stmt = stmt.where(
            or_(Diary.created_at < created, and_(Diary.created_at == created, Diary.id < last))
        )
    rows = list(
        db.scalars(stmt.order_by(Diary.created_at.desc(), Diary.id.desc()).limit(limit + 1))
    )
    more = len(rows) > limit
    rows = rows[:limit]
    items = []
    for row in rows:
        covers = diary_photos(db, row.id)
        items.append(
            DiarySummary(
                id=row.id,
                title=row.title,
                period_start=row.period_start,
                period_end=row.period_end,
                topic=row.topic,
                cover_photo_url=file_url(settings, covers[0].storage_key, now) if covers else None,
                created_at=row.created_at,
            )
        )
    return DiaryList(
        items=items,
        next_cursor=encode_cursor(rows[-1].created_at.isoformat(), rows[-1].id) if more else None,
    )


def list_pending(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, limit: int, cursor: str | None
) -> DiaryPendingList:
    get_pet(db, user_id, pet_id)
    stmt = select(Diary).where(
        Diary.user_id == user_id,
        Diary.pet_id == pet_id,
        Diary.status.in_(("generating", "draft", "failed")),
    )
    if cursor:
        created_raw, id_raw = decode_cursor(cursor, 2)
        try:
            created, last = datetime.fromisoformat(created_raw), uuid.UUID(id_raw)
            if created.tzinfo is None:
                raise ValueError("timezone required")
        except ValueError as exc:
            raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
        stmt = stmt.where(
            or_(Diary.created_at < created, and_(Diary.created_at == created, Diary.id < last))
        )
    rows = list(
        db.scalars(stmt.order_by(Diary.created_at.desc(), Diary.id.desc()).limit(limit + 1))
    )
    more = len(rows) > limit
    rows = rows[:limit]
    return DiaryPendingList(
        items=[
            DiaryPendingSummary(
                id=row.id,
                status=row.status,
                title=row.title,
                period_start=row.period_start,
                period_end=row.period_end,
                topic=row.topic,
                created_at=row.created_at,
            )
            for row in rows
        ],
        next_cursor=encode_cursor(rows[-1].created_at.isoformat(), rows[-1].id) if more else None,
    )


def _edited_paragraphs(existing: list[Any], requested: list[Paragraph]) -> list[dict[str, Any]]:
    allowed = {
        (ref["type"], str(ref["id"]))
        for paragraph in existing
        for ref in paragraph.get("sources", [])
    }
    out = []
    for index, paragraph in enumerate(requested):
        refs = [(ref.type, str(ref.id)) for ref in paragraph.sources]
        if any(ref not in allowed for ref in refs):
            raise AppError(422, "invalid_source", "다이어리의 근거 기록을 확인해 주세요.")
        original = existing[index].get("text") if index < len(existing) else None
        sources = (
            [{"type": kind, "id": ident} for kind, ident in refs]
            if paragraph.text == original
            else []
        )
        out.append({"text": paragraph.text.strip(), "sources": sources})
    return out


def approve(
    db: Session,
    storage: StorageBackend,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    diary_id: uuid.UUID,
    body: DiaryApprove,
    created_keys: list[str],
) -> Diary:
    row = owned(db, user_id, pet_id, diary_id, lock=True)
    if row.status != "draft":
        raise AppError(409, "diary_not_draft", "검토할 수 있는 초안이 아니에요.")
    if len(set(body.photo_ids)) != len(body.photo_ids):
        raise AppError(422, "invalid_photos", "같은 사진을 중복 선택할 수 없어요.")
    paragraphs = _edited_paragraphs(row.paragraphs, body.paragraphs)
    photos = list(
        db.scalars(
            select(Photo)
            .where(
                Photo.id.in_(body.photo_ids),
                Photo.user_id == user_id,
                Photo.pet_id == pet_id,
                Photo.activity_date >= row.period_start,
                Photo.activity_date <= row.period_end,
            )
            .with_for_update()
        )
    )
    by_id = {photo.id: photo for photo in photos}
    if len(by_id) != len(body.photo_ids):
        raise AppError(
            409, "photo_unavailable", "선택한 사진을 찾을 수 없어요. 다시 선택해 주세요."
        )
    for position, photo_id in enumerate(body.photo_ids):
        photo = by_id[photo_id]
        key = new_key(StorageArea.DIARY, user_id)
        data = b"".join(storage.open(photo.storage_key))
        storage.put(key, data, photo.mime_type)
        created_keys.append(key)
        db.add(
            DiaryPhoto(
                user_id=user_id,
                pet_id=pet_id,
                diary_id=row.id,
                source_photo_id=photo.id,
                storage_key=key,
                mime_type=photo.mime_type,
                caption=photo.comment,
                position=position,
            )
        )
    row.title = body.title.strip()
    row.paragraphs = paragraphs
    row.status = "approved"
    row.approved_at = utcnow()
    db.flush()
    return row


def edit(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, diary_id: uuid.UUID, body: DiaryUpdate
) -> Diary:
    row = owned(db, user_id, pet_id, diary_id, lock=True)
    if row.status != "approved":
        raise AppError(409, "diary_not_approved", "저장된 다이어리만 수정할 수 있어요.")
    if body.title is not None:
        row.title = body.title.strip()
    if body.paragraphs is not None:
        row.paragraphs = _edited_paragraphs(row.paragraphs, body.paragraphs)
    db.commit()
    return row


def remove(
    db: Session, storage: StorageBackend, user_id: uuid.UUID, pet_id: uuid.UUID, diary_id: uuid.UUID
) -> None:
    row = owned(db, user_id, pet_id, diary_id, lock=True)
    keys = [photo.storage_key for photo in diary_photos(db, row.id)]
    db.delete(row)
    db.commit()
    delete_quietly(storage, keys)


def process_one(db: Session, llm: LLMClient, now: datetime | None = None) -> bool:
    now = now or utcnow()
    row = db.scalar(
        select(Diary)
        .where(
            Diary.status == "generating",
            or_(Diary.job_locked_at.is_(None), Diary.job_locked_at < now - LEASE),
        )
        .order_by(Diary.created_at)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if row is None:
        db.rollback()
        return False
    if row.job_attempts >= MAX_ATTEMPTS:
        row.status, row.failure_code = "failed", "worker_interrupted"
        db.commit()
        return True
    row.job_locked_at = now
    row.job_attempts += 1
    diary_id, user_id, pet_id, start_date, end_date, topic = (
        row.id,
        row.user_id,
        row.pet_id,
        row.period_start,
        row.period_end,
        row.topic,
    )
    db.commit()
    try:
        sources = facts(db, user_id, pet_id, start_date, end_date)
        if not sources:
            raise AppError(422, "no_records", "기간에 확정된 기록이 없어요.")
        paragraphs = diary_ai.generate(llm, sources, topic)
        if not paragraphs:
            raise AppError(422, "no_matching_records", "주제에 맞는 기록이 없어요.")
        photos = list(
            db.scalars(
                _range(Photo, Photo.activity_date, user_id, pet_id, start_date, end_date).order_by(
                    Photo.activity_date.desc(), Photo.id.desc()
                )
            )
        )
        if topic:
            photos.sort(
                key=lambda photo: (
                    topic.casefold()
                    not in (photo.comment + " " + " ".join(t.tag for t in photo.tags)).casefold()
                )
            )
        candidates = [str(photo.id) for photo in photos[:2]]
        row = db.scalar(select(Diary).where(Diary.id == diary_id).with_for_update())
        if row is None or row.status != "generating" or row.job_locked_at != now:
            db.rollback()
            return True
        row.title = f"{start_date.isoformat()} ~ {end_date.isoformat()}" + (
            f" · {topic}" if topic else " 다이어리"
        )
        row.title = row.title[:100]
        row.paragraphs, row.candidate_photo_ids = paragraphs, candidates
        row.status, row.failure_code, row.job_locked_at = "draft", None, None
        db.commit()
    except Exception as exc:
        db.rollback()
        row = db.scalar(select(Diary).where(Diary.id == diary_id).with_for_update())
        if row is not None and row.status == "generating" and row.job_locked_at == now:
            row.status = "failed"
            row.failure_code = (
                exc.code if isinstance(exc, (AIError, AppError)) else "generation_failed"
            )
            row.job_locked_at = None
            db.commit()
    return True
