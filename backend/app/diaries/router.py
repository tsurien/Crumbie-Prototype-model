"""Diary draft, approval, editing, sharing and export endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core import idempotency
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, AppError
from app.core.idempotency import idempotency_header
from app.core.pagination import Cursor, Limit
from app.core.security import CurrentPrincipal
from app.core.storage import Storage, StorageError, delete_quietly
from app.core.timeutil import Now
from app.diaries import pdf, service, share
from app.diaries.schemas import (
    DiaryApprove,
    DiaryCreate,
    DiaryCreateOut,
    DiaryList,
    DiaryOut,
    DiaryPendingList,
    DiaryShareCreate,
    DiaryShareOut,
    DiaryUpdate,
    PublicDiaryOut,
)

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
IdempotencyKey = Annotated[str, Depends(idempotency_header)]
router = APIRouter(
    prefix="/api/v1/pets/{pet_id}/diaries", tags=["diaries"], responses=ERROR_RESPONSES
)
public_router = APIRouter(
    prefix="/api/v1/public/diary-shares", tags=["public"], responses=ERROR_RESPONSES
)


@router.post("", response_model=DiaryCreateOut, status_code=202)
def create(
    pet_id: uuid.UUID,
    body: DiaryCreate,
    p: CurrentPrincipal,
    db: DbSession,
    key: IdempotencyKey,
    now: Now,
    response: Response,
) -> DiaryCreateOut:
    req_hash = idempotency.request_hash("diary", str(pet_id), body.model_dump(mode="json"))
    try:
        claim = idempotency.begin(db, p.user_id, key, req_hash, now)
    except idempotency.Replay as replay:
        response.headers["Idempotent-Replayed"] = "true"
        return DiaryCreateOut.model_validate(replay.body)
    try:
        out = service.start(db, p.user_id, pet_id, body)
        idempotency.complete(db, claim, 202, out.model_dump(mode="json"))
        db.commit()
        return out
    except Exception:
        idempotency.abandon(db, claim)
        raise


@router.get("", response_model=DiaryList)
def list_diaries(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> DiaryList:
    return service.list_approved(db, settings, p.user_id, pet_id, limit, cursor, now)


@router.get("/pending", response_model=DiaryPendingList)
def list_pending(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> DiaryPendingList:
    return service.list_pending(db, p.user_id, pet_id, limit, cursor)


@router.get("/{diary_id}", response_model=DiaryOut)
def get_diary(
    pet_id: uuid.UUID,
    diary_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
) -> DiaryOut:
    return service.to_out(db, settings, service.owned(db, p.user_id, pet_id, diary_id), now)


@router.post("/{diary_id}/approve", response_model=DiaryOut)
def approve(
    pet_id: uuid.UUID,
    diary_id: uuid.UUID,
    body: DiaryApprove,
    p: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    storage: Storage,
    key: IdempotencyKey,
    now: Now,
    response: Response,
) -> DiaryOut:
    req_hash = idempotency.request_hash(
        "diary-approve", str(diary_id), body.model_dump(mode="json")
    )
    try:
        claim = idempotency.begin(db, p.user_id, key, req_hash, now)
    except idempotency.Replay:
        response.headers["Idempotent-Replayed"] = "true"
        return service.to_out(db, settings, service.owned(db, p.user_id, pet_id, diary_id), now)
    created: list[str] = []
    try:
        row = service.approve(db, storage, p.user_id, pet_id, diary_id, body, created)
        idempotency.complete(db, claim, 200, {"diary_id": str(row.id)})
        db.commit()
        return service.to_out(db, settings, row, now)
    except Exception:
        db.rollback()
        delete_quietly(storage, created)
        idempotency.abandon(db, claim)
        raise


@router.patch("/{diary_id}", response_model=DiaryOut)
def edit(
    pet_id: uuid.UUID,
    diary_id: uuid.UUID,
    body: DiaryUpdate,
    p: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
) -> DiaryOut:
    return service.to_out(db, settings, service.edit(db, p.user_id, pet_id, diary_id, body), now)


@router.delete("/{diary_id}", status_code=204)
def delete(
    pet_id: uuid.UUID, diary_id: uuid.UUID, p: CurrentPrincipal, db: DbSession, storage: Storage
) -> Response:
    service.remove(db, storage, p.user_id, pet_id, diary_id)
    return Response(status_code=204)


@router.get(
    "/{diary_id}/export.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def export_pdf(
    pet_id: uuid.UUID, diary_id: uuid.UUID, p: CurrentPrincipal, db: DbSession, storage: Storage
) -> Response:
    row = service.owned(db, p.user_id, pet_id, diary_id)
    if row.status != "approved":
        raise AppError(409, "diary_not_approved", "저장된 다이어리만 PDF로 내보낼 수 있어요.")
    data = pdf.export(row, service.diary_photos(db, row.id), storage)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="diary.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/{diary_id}/share-links", response_model=DiaryShareOut, status_code=201)
def create_share(
    pet_id: uuid.UUID,
    diary_id: uuid.UUID,
    body: DiaryShareCreate,
    p: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
) -> DiaryShareOut:
    return share.create(db, settings, p.user_id, pet_id, diary_id, body, now)


@router.get("/{diary_id}/share-links", response_model=list[DiaryShareOut])
def list_shares(
    pet_id: uuid.UUID, diary_id: uuid.UUID, p: CurrentPrincipal, db: DbSession, now: Now
) -> list[DiaryShareOut]:
    return share.list_links(db, p.user_id, pet_id, diary_id, now)


@router.delete("/{diary_id}/share-links/{link_id}", status_code=204)
def revoke_share(
    pet_id: uuid.UUID, diary_id: uuid.UUID, link_id: uuid.UUID, p: CurrentPrincipal, db: DbSession
) -> Response:
    share.revoke(db, p.user_id, pet_id, diary_id, link_id)
    return Response(status_code=204)


@public_router.get("/{token}", response_model=PublicDiaryOut)
def read_share(token: str, db: DbSession, now: Now, response: Response) -> PublicDiaryOut:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return share.read(db, token, now)


@public_router.get("/{token}/photos/{photo_id}", response_class=StreamingResponse)
def read_share_photo(
    token: str, photo_id: uuid.UUID, db: DbSession, storage: Storage, now: Now
) -> StreamingResponse:
    photo = share.photo(db, token, photo_id, now)
    try:
        stream = storage.open(photo.storage_key)
    except (FileNotFoundError, StorageError) as exc:
        raise AppError(404, "share_not_found", "공유가 끝났거나 없는 링크예요.") from exc
    return StreamingResponse(
        stream,
        media_type=photo.mime_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
