"""Photo album rules (FR-016~023, FR-064, FR-065, NFR-009). Other domains call these functions.

Files are written to storage before the database commit. If the commit fails the new files
are removed again; if a photo is deleted the files are removed after the commit. A crash in
between can leave an orphan file but never a row that points to a missing file.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.activities import service as activities_service
from app.activities.models import Activity, ActivityType, DateSource, TagOrigin
from app.core import idempotency
from app.core.config import Settings
from app.core.errors import AppError, ErrorDetail
from app.core.images import OUTPUT_MIME, process_photo
from app.core.models import utcnow
from app.core.pagination import decode_cursor, encode_cursor
from app.core.security import get_owned_or_404
from app.core.storage import (
    StorageArea,
    StorageBackend,
    delete_quietly,
    new_key,
    sign_file_token,
)
from app.core.timeutil import business_date
from app.pets import service as pets_service
from app.photos.models import TAGS_PER_PHOTO, Photo, PhotoTag, ShareLink
from app.photos.schemas import (
    ActivityBrief,
    PhotoList,
    PhotoOut,
    PhotoUpdate,
    PhotoUploadResult,
    PublicShareOut,
    ShareLinkCreate,
    ShareLinkOut,
)

FILE_PATH = "/api/v1/files/"
COMMENT_FROM_CHAT_MAX = 100


def _not_found() -> AppError:
    return AppError(404, "not_found", "찾을 수 없어요.")


# --- output -------------------------------------------------------------------------------


def file_url(settings: Settings, key: str, now: datetime) -> str:
    return FILE_PATH + sign_file_token(settings, key, OUTPUT_MIME, now)


def _briefs(db: Session, photos: list[Photo]) -> dict[uuid.UUID, ActivityBrief]:
    ids = {p.activity_id for p in photos if p.activity_id}
    if not ids:
        return {}
    rows = db.scalars(select(Activity).where(Activity.id.in_(ids)))
    return {
        a.id: ActivityBrief(
            id=a.id, type=ActivityType(a.type), title=a.title, occurred_on=a.occurred_on
        )
        for a in rows
    }


def to_outs(db: Session, settings: Settings, photos: list[Photo], now: datetime) -> list[PhotoOut]:
    briefs = _briefs(db, photos)
    return [
        PhotoOut(
            id=p.id,
            pet_id=p.pet_id,
            url=file_url(settings, p.storage_key, now),
            thumbnail_url=file_url(settings, p.thumbnail_key, now),
            width=p.width,
            height=p.height,
            activity_date=p.activity_date,
            activity_date_source=DateSource(p.activity_date_source),
            taken_at=p.taken_at,
            posted_at=p.posted_at,
            comment=p.comment,
            tags=[t.tag for t in p.tags],
            activity_id=p.activity_id,
            activity=briefs.get(p.activity_id) if p.activity_id else None,
            created_at=p.created_at,
        )
        for p in photos
    ]


def to_out(db: Session, settings: Settings, photo: Photo, now: datetime) -> PhotoOut:
    return to_outs(db, settings, [photo], now)[0]


# --- loading ------------------------------------------------------------------------------


def _owned_pet(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID) -> None:
    pets_service.get_pet(db, user_id, pet_id)  # 404 for another user's pet


def get_photo(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, photo_id: uuid.UUID) -> Photo:
    _owned_pet(db, user_id, pet_id)
    photo = get_owned_or_404(db, Photo, photo_id, user_id)
    if photo.pet_id != pet_id:
        raise _not_found()
    return photo


def load_for_message(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, photo_ids: list[uuid.UUID]
) -> list[Photo]:
    """Photos named in a chat message: all must be this user's photos of this pet."""
    unique = list(dict.fromkeys(photo_ids))
    rows = {
        p.id: p
        for p in db.scalars(
            select(Photo).where(
                Photo.id.in_(unique), Photo.user_id == user_id, Photo.pet_id == pet_id
            )
        )
    }
    if len(rows) != len(unique):
        raise AppError(404, "photo_not_found", "올린 사진을 찾을 수 없어요. 다시 올려 주세요.")
    return [rows[i] for i in unique]


# --- upload -------------------------------------------------------------------------------


@dataclass
class UploadedFile:
    filename: str
    data: bytes


def _check_date(value: date, today: date) -> None:
    if value > today:
        raise activities_service.future_date_error("activity_date")


def upload_photos(
    db: Session,
    storage: StorageBackend,
    settings: Settings,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    files: list[UploadedFile],
    *,
    taken_at: datetime | None,
    activity_date: date | None,
    comment: str,
    key: str,
    now: datetime,
) -> tuple[PhotoUploadResult, bool]:
    """Returns (result, replayed). All files are saved, or none."""
    _owned_pet(db, user_id, pet_id)
    if not files:
        raise AppError(422, "no_files", "올릴 사진을 선택해 주세요.")
    if len(files) > settings.photos_per_upload:
        raise AppError(
            422,
            "too_many_files",
            f"사진은 한 번에 {settings.photos_per_upload}장까지 올릴 수 있어요.",
        )
    today = business_date(now, settings.business_timezone)
    if activity_date is not None:
        _check_date(activity_date, today)
    processed = [process_photo(f.data, settings) for f in files]  # validates before any write
    digest = [hashlib.sha256(f.data).hexdigest() for f in files]
    req_hash = idempotency.request_hash(
        "photos", str(pet_id), digest, taken_at, activity_date, comment.strip()
    )
    try:
        claim = idempotency.begin(db, user_id, key, req_hash, now)
    except idempotency.Replay as replay:
        ids = [uuid.UUID(i) for i in replay.body.get("photo_ids", [])]
        rows = {p.id: p for p in db.scalars(select(Photo).where(Photo.id.in_(ids)))}
        photos = [rows[i] for i in ids if i in rows and rows[i].user_id == user_id]
        return PhotoUploadResult(items=to_outs(db, settings, photos, now)), True

    written: list[str] = []
    try:
        photos: list[Photo] = []
        for item in processed:
            key_main = new_key(StorageArea.PHOTOS, user_id)
            key_thumb = new_key(StorageArea.PHOTOS, user_id, "thumb")
            storage.put(key_main, item.data, OUTPUT_MIME)
            written.append(key_main)
            storage.put(key_thumb, item.thumbnail, OUTPUT_MIME)
            written.append(key_thumb)
            photo = Photo(
                user_id=user_id,
                pet_id=pet_id,
                storage_key=key_main,
                thumbnail_key=key_thumb,
                mime_type=OUTPUT_MIME,
                width=item.width,
                height=item.height,
                size_bytes=len(item.data),
                taken_at=taken_at or item.taken_at,
                activity_date=activity_date or today,
                activity_date_source=DateSource.USER
                if activity_date
                else DateSource.POSTING_DEFAULT,
                posted_at=now,
                comment=comment.strip(),
            )
            db.add(photo)
            photos.append(photo)
        db.flush()
        idempotency.complete(db, claim, 201, {"photo_ids": [str(p.id) for p in photos]})
        db.commit()
    except Exception:
        delete_quietly(storage, written)
        idempotency.abandon(db, claim)
        raise
    return PhotoUploadResult(items=to_outs(db, settings, photos, now)), False


# --- list, update, delete -----------------------------------------------------------------


def list_photos(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    *,
    date_from: date | None,
    date_to: date | None,
    tag: str | None,
    limit: int,
    cursor: str | None,
    now: datetime,
) -> PhotoList:
    """Newest album day first, then newest upload first."""
    _owned_pet(db, user_id, pet_id)
    if date_from and date_to and date_from > date_to:
        raise AppError(400, "invalid_date_range", "시작일이 종료일보다 늦어요.")
    query = select(Photo).where(Photo.user_id == user_id, Photo.pet_id == pet_id)
    if date_from:
        query = query.where(Photo.activity_date >= date_from)
    if date_to:
        query = query.where(Photo.activity_date <= date_to)
    if tag:
        wanted = " ".join(tag.strip().lstrip("#").split())
        query = query.where(Photo.id.in_(select(PhotoTag.photo_id).where(PhotoTag.tag == wanted)))
    if cursor:
        day_raw, id_raw = decode_cursor(cursor, 2)
        try:
            day, last_id = date.fromisoformat(day_raw), uuid.UUID(id_raw)
        except ValueError as exc:
            raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
        query = query.where(
            or_(
                Photo.activity_date < day,
                and_(Photo.activity_date == day, Photo.id < last_id),
            )
        )
    rows = list(
        db.scalars(query.order_by(Photo.activity_date.desc(), Photo.id.desc()).limit(limit + 1))
    )
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = encode_cursor(rows[-1].activity_date.isoformat(), rows[-1].id)
    return PhotoList(items=to_outs(db, settings, rows, now), next_cursor=next_cursor)


def _set_tags(photo: Photo, user_id: uuid.UUID, tags: list[str]) -> None:
    kept = {t.tag: t for t in photo.tags}
    photo.tags = [
        kept.get(tag) or PhotoTag(user_id=user_id, tag=tag, origin=TagOrigin.MANUAL) for tag in tags
    ]


def update_photo(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
    data: PhotoUpdate,
    today: date,
) -> Photo:
    photo = get_photo(db, user_id, pet_id, photo_id)
    new_date = data.activity_date
    if new_date is not None and new_date != photo.activity_date:
        _check_date(new_date, today)
        activity = (
            activities_service.get_activity(db, user_id, pet_id, photo.activity_id)
            if photo.activity_id
            else None
        )
        if activity is not None and data.update_linked_activity is None:
            message = "연결된 활동의 날짜도 함께 바꿀지 정해 주세요. (update_linked_activity)"
            raise AppError(
                409,
                "confirm_activity_date_change",
                message,
                [
                    ErrorDetail(
                        field="update_linked_activity",
                        message=message,
                        type="confirm_activity_date_change",
                    )
                ],
            )
        photo.activity_date = new_date
        photo.activity_date_source = DateSource.USER
        if activity is not None and data.update_linked_activity:
            activities_service.change_activity_date(db, activity, new_date)
    if data.comment is not None:
        photo.comment = data.comment
    if data.tags is not None:
        _set_tags(photo, user_id, data.tags)  # tags never create or change activities (FR-021)
    db.flush()
    db.commit()
    db.refresh(photo)
    return photo


def delete_photo(
    db: Session,
    storage: StorageBackend,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
) -> None:
    """Remove the album copy. Diary copies are independent files (step 11, FR-022): untouched.

    Share links go with the photo (CASCADE) and chat attachments keep the message (SET NULL).
    """
    photo = get_photo(db, user_id, pet_id, photo_id)
    keys = [photo.storage_key, photo.thumbnail_key]
    db.delete(photo)
    db.commit()
    delete_quietly(storage, keys)


# --- link photos and activities (FR-065) ----------------------------------------------------


def link_activity(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, photo_id: uuid.UUID, activity_id: uuid.UUID
) -> Photo:
    """Attach a photo to an existing activity. Linking never creates or counts an activity."""
    photo = get_photo(db, user_id, pet_id, photo_id)
    activity = activities_service.get_activity(db, user_id, pet_id, activity_id)
    photo.activity_id = activity.id
    # The photo belongs to the day of its activity, as everywhere else in the album.
    photo.activity_date = activity.occurred_on
    photo.activity_date_source = DateSource.USER
    db.commit()
    db.refresh(photo)
    return photo


def unlink_activity(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, photo_id: uuid.UUID
) -> Photo:
    photo = get_photo(db, user_id, pet_id, photo_id)
    photo.activity_id = None
    db.commit()
    db.refresh(photo)
    return photo


def attach_to_activity(db: Session, photos: list[Photo], activity: Activity) -> list[Photo]:
    """Chat flow: photos sent with a record go to the activity saved from that message.

    Photos that already belong to an activity are left alone. The activity's tags (taken from
    the user's own words) become photo tags; nothing is guessed from the image (FR-016).
    No commit: the caller owns the transaction.
    """
    linked: list[Photo] = []
    for photo in photos:
        if photo.activity_id is not None:
            continue
        photo.activity_id = activity.id
        photo.activity_date = activity.occurred_on
        photo.activity_date_source = activity.date_source
        have = {t.tag for t in photo.tags}
        for tag in activity.tags:
            if tag.tag not in have and len(photo.tags) < TAGS_PER_PHOTO:
                photo.tags.append(
                    PhotoTag(user_id=photo.user_id, tag=tag.tag, origin=TagOrigin.AUTO)
                )
        linked.append(photo)
    return linked


def attach_by_ids(
    db: Session, user_id: uuid.UUID, photo_ids: list[uuid.UUID], activity: Activity
) -> list[Photo]:
    """`attach_to_activity` for ids remembered in a pending chat question."""
    if not photo_ids:
        return []
    photos = list(
        db.scalars(select(Photo).where(Photo.id.in_(photo_ids), Photo.user_id == user_id))
    )
    return attach_to_activity(db, photos, activity)


def set_comment_from_chat(photos: list[Photo], text: str) -> None:
    """The user's words become the one-line comment of photos that have none (FR-016)."""
    line = " ".join(text.split())[:COMMENT_FROM_CHAT_MAX]
    if not line:
        return
    for photo in photos:
        if not photo.comment:
            photo.comment = line


# --- share links (FR-023, Q-16) -------------------------------------------------------------


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _share_out(link: ShareLink, url: str | None = None) -> ShareLinkOut:
    assert link.photo_id is not None  # noqa: S101 (step 7 links always point to a photo)
    return ShareLinkOut(
        id=link.id,
        target_type="photo",
        target_id=link.photo_id,
        shared_fields=list(link.shared_fields),
        expires_at=link.expires_at,
        created_at=link.created_at,
        url=url,
    )


def create_share_link(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
    data: ShareLinkCreate,
    now: datetime,
) -> ShareLinkOut:
    photo = get_photo(db, user_id, pet_id, photo_id)
    days = 7
    token = secrets.token_urlsafe(32)
    link = ShareLink(
        user_id=user_id,
        photo_id=photo.id,
        token_hash=_hash_token(token),
        shared_fields=list(dict.fromkeys(data.shared_fields)),
        expires_at=now + timedelta(days=days),
    )
    db.add(link)
    db.commit()
    db.refresh(link)
    base = settings.frontend_base_url.rstrip("/")
    return _share_out(link, url=f"{base}/share/{token}")


def list_share_links(
    db: Session, user_id: uuid.UUID, target_id: uuid.UUID, now: datetime
) -> list[ShareLinkOut]:
    """Active (not expired) links of one photo, to show "shared" state (FR-023)."""
    rows = db.scalars(
        select(ShareLink)
        .where(
            ShareLink.user_id == user_id,
            ShareLink.photo_id == target_id,
            ShareLink.expires_at > now,
        )
        .order_by(ShareLink.created_at.desc())
    )
    return [_share_out(link) for link in rows]


def delete_share_link(db: Session, user_id: uuid.UUID, link_id: uuid.UUID) -> None:
    link = get_owned_or_404(db, ShareLink, link_id, user_id)
    db.delete(link)
    db.commit()


def read_public_share(
    db: Session, settings: Settings, token: str, now: datetime | None = None
) -> PublicShareOut:
    """Anonymous view of a shared photo. Expired, removed and unknown links look the same."""
    now = now or utcnow()
    link = db.scalar(select(ShareLink).where(ShareLink.token_hash == _hash_token(token)))
    if link is None or link.expires_at <= now or link.photo_id is None:
        raise AppError(404, "share_not_found", "공유가 끝났거나 없는 링크예요.")
    photo = db.get(Photo, link.photo_id)
    if photo is None:
        raise AppError(404, "share_not_found", "공유가 끝났거나 없는 링크예요.")
    # Only the image and the optional one-line comment are shared in v2.9.
    fields: set[Any] = set(link.shared_fields)
    comment = photo.comment if "comment" in fields else None
    image_url = file_url(settings, photo.storage_key, now)
    return PublicShareOut(
        target_type="photo",
        image_url=image_url,
        thumbnail_url=file_url(settings, photo.thumbnail_key, now),
        comment=comment,
        activity_date=None,
        tags=None,
        pet_name=None,
        expires_at=link.expires_at,
        og={
            "og:title": "크럼비에서 공유한 사진",
            "og:description": comment or "",
            "og:image": image_url,
        },
    )
