"""Scoped, revocable public diary links."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import get_owned_or_404
from app.diaries import service
from app.diaries.models import Diary, DiaryPhoto
from app.diaries.schemas import DiaryShareCreate, DiaryShareOut, PublicDiaryOut
from app.photos.models import ShareLink


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _out(link: ShareLink, url: str | None = None) -> DiaryShareOut:
    fields = set(link.shared_fields)
    return DiaryShareOut(
        id=link.id,
        expires_at=link.expires_at,
        created_at=link.created_at,
        url=url,
        include_title=True,
        include_body="body" in fields,
        photo_ids=[uuid.UUID(field[6:]) for field in fields if field.startswith("photo:")],
    )


def create(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    diary_id: uuid.UUID,
    body: DiaryShareCreate,
    now: datetime,
) -> DiaryShareOut:
    diary = service.owned(db, user_id, pet_id, diary_id, lock=True)
    if diary.status != "approved":
        raise AppError(409, "diary_not_approved", "저장된 다이어리만 공유할 수 있어요.")
    owned = {p.id for p in service.diary_photos(db, diary.id)}
    if len(set(body.photo_ids)) != len(body.photo_ids) or not set(body.photo_ids) <= owned:
        raise AppError(422, "invalid_photos", "공유할 사진을 확인해 주세요.")
    fields = ["title"] + (["body"] if body.include_body else []) + [
        f"photo:{pid}" for pid in body.photo_ids
    ]
    if not fields:
        raise AppError(422, "empty_share", "공유할 내용을 선택해 주세요.")
    token = secrets.token_urlsafe(32)
    link = ShareLink(
        user_id=user_id,
        diary_id=diary.id,
        token_hash=_hash(token),
        shared_fields=fields,
        expires_at=now + timedelta(days=7),
    )
    db.add(link)
    db.commit()
    db.refresh(link)
    return _out(link, f"{settings.frontend_base_url.rstrip('/')}/share/{token}")


def list_links(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, diary_id: uuid.UUID, now: datetime
) -> list[DiaryShareOut]:
    service.owned(db, user_id, pet_id, diary_id)
    links = db.scalars(
        select(ShareLink)
        .where(
            ShareLink.user_id == user_id, ShareLink.diary_id == diary_id, ShareLink.expires_at > now
        )
        .order_by(ShareLink.created_at.desc())
    )
    return [_out(link) for link in links]


def revoke(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, diary_id: uuid.UUID, link_id: uuid.UUID
) -> None:
    service.owned(db, user_id, pet_id, diary_id)
    link = get_owned_or_404(db, ShareLink, link_id, user_id)
    if link.diary_id != diary_id:
        raise AppError(404, "not_found", "찾을 수 없어요.")
    db.delete(link)
    db.commit()


def _public(db: Session, token: str, now: datetime) -> tuple[ShareLink, Diary]:
    link = db.scalar(select(ShareLink).where(ShareLink.token_hash == _hash(token)))
    if link is None or link.expires_at <= now or link.diary_id is None:
        raise AppError(404, "share_not_found", "공유가 끝났거나 없는 링크예요.")
    diary = db.get(Diary, link.diary_id)
    if diary is None or diary.status != "approved":
        raise AppError(404, "share_not_found", "공유가 끝났거나 없는 링크예요.")
    return link, diary


def read(db: Session, token: str, now: datetime) -> PublicDiaryOut:
    link, diary = _public(db, token, now)
    selected = {field[6:] for field in link.shared_fields if field.startswith("photo:")}
    photos = [photo for photo in service.diary_photos(db, diary.id) if str(photo.id) in selected]
    return PublicDiaryOut(
        title=diary.title,
        paragraphs=[paragraph["text"] for paragraph in diary.paragraphs]
        if "body" in link.shared_fields
        else None,
        photo_urls=[f"/api/v1/public/diary-shares/{token}/photos/{photo.id}" for photo in photos],
        expires_at=link.expires_at,
    )


def photo(db: Session, token: str, photo_id: uuid.UUID, now: datetime) -> DiaryPhoto:
    link, diary = _public(db, token, now)
    if f"photo:{photo_id}" not in link.shared_fields:
        raise AppError(404, "share_not_found", "공유가 끝났거나 없는 링크예요.")
    photo = db.get(DiaryPhoto, photo_id)
    if photo is None or photo.diary_id != diary.id:
        raise AppError(404, "share_not_found", "공유가 끝났거나 없는 링크예요.")
    return photo
