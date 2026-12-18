"""Photo album (step 7): /api/v1/pets/{pet_id}/photos, share links and file serving.

Image bytes are served only by `GET /api/v1/files/{token}` (short-lived signed URL given to the
owner in photo responses) and by the public share view, never as a static folder (NFR-004).
"""

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, AppError, ErrorResponse
from app.core.idempotency import idempotency_header
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit
from app.core.security import CurrentPrincipal
from app.core.storage import Storage, StorageError, read_file_token
from app.core.timeutil import Now, Today
from app.photos import service
from app.photos.schemas import (
    LinkActivity,
    PhotoList,
    PhotoOut,
    PhotoUpdate,
    PhotoUploadResult,
    PublicShareOut,
    ShareLinkCreate,
    ShareLinkOut,
)

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
IdempotencyKey = Annotated[str, Depends(idempotency_header)]
REPLAY_HEADER = "Idempotent-Replayed"
UNAUTHORIZED = {401: {"model": ErrorResponse, "description": "로그인 필요"}}
NOT_FOUND = {404: {"model": ErrorResponse, "description": "없거나 다른 사용자의 반려동물·사진"}}

router = APIRouter(
    prefix="/api/v1/pets/{pet_id}/photos",
    tags=["photos"],
    responses={**ERROR_RESPONSES, **UNAUTHORIZED, **NOT_FOUND},
)


def _read_uploads(files: list[UploadFile], settings: Settings) -> list[service.UploadedFile]:
    uploads = []
    for item in files:
        # One byte more than the limit tells us it is too big without loading a huge file.
        data = item.file.read(settings.photo_max_bytes + 1)
        uploads.append(service.UploadedFile(filename=item.filename or "", data=data))
    return uploads


@router.post(
    "",
    response_model=PhotoUploadResult,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse, "description": "Idempotency-Key 없음·형식 오류"},
        413: {"model": ErrorResponse, "description": "파일이 너무 큼 (file_too_large)"},
        415: {"model": ErrorResponse, "description": "이미지가 아님 (unsupported_file_type)"},
        422: {"model": ErrorResponse, "description": "읽을 수 없는 사진·너무 큰 해상도·미래 날짜"},
    },
)
def upload_photos(
    pet_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    storage: Storage,
    settings: AppSettings,
    key: IdempotencyKey,
    now: Now,
    response: Response,
    files: Annotated[
        list[UploadFile], File(description="사진 파일 (JPEG·PNG·WebP, 한 번에 여러 장)")
    ],
    taken_at: Annotated[
        datetime | None, Form(description="촬영 시각. 없으면 사진 속 EXIF 값을 참고")
    ] = None,
    activity_date: Annotated[
        date | None, Form(description="날짜를 알면 입력. 없으면 오늘(게시일)")
    ] = None,
    comment: Annotated[str, Form(description="한 줄 코멘트 (선택)", max_length=200)] = "",
) -> PhotoUploadResult:
    """사진 올리기. 내용으로 이미지인지 확인하고, 위치(GPS) 등 메타데이터를 모두 지운 뒤 저장한다.

    - 사진 하나라도 문제가 있으면 전부 저장하지 않는다.
    - 날짜를 입력하지 않으면 활동일은 게시일(오늘, 한국 시간)이고 출처는 `posting_default`다.
    - 올린 사진의 `id`를 채팅 메시지의 `photo_ids`로 보내면 챗봇이 기록과 연결한다.
    - `Idempotency-Key` 필수. 같은 키로 다시 보내면 사진이 중복으로 생기지 않는다.
    """
    result, replayed = service.upload_photos(
        db,
        storage,
        settings,
        principal.user_id,
        pet_id,
        _read_uploads(files, settings),
        taken_at=taken_at,
        activity_date=activity_date,
        comment=comment,
        key=key,
        now=now,
    )
    if replayed:
        response.headers[REPLAY_HEADER] = "true"
    return result


@router.get("", response_model=PhotoList)
def list_photos(
    pet_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    date_from: Annotated[date | None, Query(alias="from", description="활동일 시작 (포함)")] = None,
    date_to: Annotated[date | None, Query(alias="to", description="활동일 끝 (포함)")] = None,
    tag: Annotated[str | None, Query(description="이 태그가 붙은 사진만")] = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> PhotoList:
    """사진 목록. 날짜 최신순."""
    return service.list_photos(
        db,
        settings,
        principal.user_id,
        pet_id,
        date_from=date_from,
        date_to=date_to,
        tag=tag,
        limit=limit,
        cursor=cursor,
        now=now,
    )


@router.get("/{photo_id}", response_model=PhotoOut)
def get_photo(
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
) -> PhotoOut:
    """사진 상세. 연결된 활동이 있으면 `activity`에 요약이 들어 있다."""
    photo = service.get_photo(db, principal.user_id, pet_id, photo_id)
    return service.to_out(db, settings, photo, now)


@router.patch(
    "/{photo_id}",
    response_model=PhotoOut,
    responses={
        409: {
            "model": ErrorResponse,
            "description": "연결된 활동이 있는데 update_linked_activity가 없음 "
            "(confirm_activity_date_change)",
        }
    },
)
def update_photo(
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
    body: PhotoUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    today: Today,
) -> PhotoOut:
    """코멘트·태그·날짜 수정. 보낸 항목만 바뀐다.

    태그나 코멘트만 바꿔도 활동 기록은 늘거나 줄지 않는다. 연결된 활동이 있는 사진의 날짜를
    바꾸면 `update_linked_activity`로 활동일도 같이 바꿀지 알려 줘야 한다 (없으면 409).
    """
    photo = service.update_photo(db, principal.user_id, pet_id, photo_id, body, today)
    return service.to_out(db, settings, photo, now)


@router.delete("/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_photo(
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    storage: Storage,
) -> Response:
    """사진 삭제. 파일도 함께 지운다. 이미 저장한 다이어리의 사진 사본은 그대로 남고,
    이 사진의 공유 링크는 바로 무효가 된다."""
    service.delete_photo(db, storage, principal.user_id, pet_id, photo_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{photo_id}/activity", response_model=PhotoOut)
def link_activity(
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
    body: LinkActivity,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
) -> PhotoOut:
    """지난 활동에 사진 연결. 사진 날짜는 활동일로 맞춰지고, 활동 횟수는 늘지 않는다."""
    photo = service.link_activity(db, principal.user_id, pet_id, photo_id, body.activity_id)
    return service.to_out(db, settings, photo, now)


@router.delete("/{photo_id}/activity", response_model=PhotoOut)
def unlink_activity(
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
) -> PhotoOut:
    """활동과 사진 연결 해제. 사진과 활동은 둘 다 남는다."""
    photo = service.unlink_activity(db, principal.user_id, pet_id, photo_id)
    return service.to_out(db, settings, photo, now)


@router.post(
    "/{photo_id}/share-links", response_model=ShareLinkOut, status_code=status.HTTP_201_CREATED
)
def create_share_link(
    pet_id: uuid.UUID,
    photo_id: uuid.UUID,
    body: ShareLinkCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    now: Now,
) -> ShareLinkOut:
    """카카오톡 등으로 보낼 공유 링크. 이미지만 공개되고, 코멘트·날짜·태그·반려동물 이름은
    `shared_fields`에 넣은 것만 공개된다. `url`은 이 응답에서만 볼 수 있다."""
    return service.create_share_link(db, settings, principal.user_id, pet_id, photo_id, body, now)


# --- share links, public view, files ----------------------------------------------------------

share_router = APIRouter(prefix="/api/v1/share-links", tags=["share-links"])


@share_router.get(
    "",
    response_model=list[ShareLinkOut],
    responses={**ERROR_RESPONSES, **UNAUTHORIZED},
)
def list_share_links(
    principal: CurrentPrincipal,
    db: DbSession,
    now: Now,
    target_id: Annotated[uuid.UUID, Query(description="사진 id")],
    target_type: Annotated[str, Query(pattern="^photo$", description="지금은 photo만")] = "photo",
) -> list[ShareLinkOut]:
    """이 사진의 활성(만료 전) 공유 링크 목록. `url`은 보여 주지 않는다."""
    return service.list_share_links(db, principal.user_id, target_id, now)


@share_router.delete(
    "/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**ERROR_RESPONSES, **UNAUTHORIZED, **NOT_FOUND},
)
def delete_share_link(link_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> Response:
    """공유 해제. 링크는 바로 무효가 된다."""
    service.delete_share_link(db, principal.user_id, link_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


public_router = APIRouter(prefix="/api/v1/public", tags=["public"])


@public_router.get(
    "/shares/{token}",
    response_model=PublicShareOut,
    responses={**ERROR_RESPONSES, 404: {"model": ErrorResponse, "description": "만료·해제·없음"}},
)
def read_public_share(
    token: str, db: DbSession, settings: AppSettings, response: Response
) -> PublicShareOut:
    """로그인 없이 보는 공유 화면 데이터. 공유한 항목만 들어 있다."""
    response.headers["Cache-Control"] = "no-store"
    return service.read_public_share(db, settings, token)


files_router = APIRouter(prefix="/api/v1/files", tags=["files"])


@files_router.get(
    "/{token}",
    response_class=StreamingResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {"model": ErrorResponse}},
)
def get_file(token: str, settings: AppSettings, storage: Storage) -> StreamingResponse:
    """서명된 주소로 이미지 받기. 주소는 몇 분만 유효하고 사진 응답에서만 받을 수 있다."""
    key, content_type = read_file_token(settings, token)
    try:
        stream = storage.open(key)
    except (FileNotFoundError, StorageError) as exc:
        raise AppError(404, "not_found", "찾을 수 없어요.") from exc
    return StreamingResponse(
        stream,
        media_type=content_type,
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
    )
