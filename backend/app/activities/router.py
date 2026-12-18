"""/api/v1/pets/{pet_id}/activities: read, edit and delete saved activities (FR-024, FR-027).

Activities are created by the chatbot (POST /api/v1/conversations/{id}/messages).
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.activities import service
from app.activities.models import ActivityType
from app.activities.schemas import ActivityList, ActivityOut, ActivityUpdate
from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, ErrorResponse
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit
from app.core.security import CurrentPrincipal
from app.core.timeutil import Today

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(
    prefix="/api/v1/pets/{pet_id}/activities",
    tags=["activities"],
    responses={
        **ERROR_RESPONSES,
        401: {"model": ErrorResponse, "description": "로그인 필요"},
        404: {"model": ErrorResponse, "description": "없거나 다른 사용자의 반려동물·활동"},
    },
)


@router.get("", response_model=ActivityList)
def list_activities(
    pet_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    date_from: Annotated[date | None, Query(alias="from", description="활동일 시작 (포함)")] = None,
    date_to: Annotated[date | None, Query(alias="to", description="활동일 끝 (포함)")] = None,
    type: Annotated[ActivityType | None, Query(description="활동 유형")] = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> ActivityList:
    """활동 목록. 활동일 최신순."""
    return service.list_activities(
        db,
        principal.user_id,
        pet_id,
        date_from=date_from,
        date_to=date_to,
        activity_type=type,
        limit=limit,
        cursor=cursor,
    )


@router.get("/{activity_id}", response_model=ActivityOut)
def get_activity(
    pet_id: uuid.UUID, activity_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ActivityOut:
    """활동 상세 (저장 결과 카드의 참조로 연다, FR-027)."""
    return service.to_out(db, service.get_activity(db, principal.user_id, pet_id, activity_id))


@router.patch("/{activity_id}", response_model=ActivityOut)
def update_activity(
    pet_id: uuid.UUID,
    activity_id: uuid.UUID,
    body: ActivityUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
    today: Today,
) -> ActivityOut:
    """활동 수정. 보낸 항목만 바뀐다. 활동일을 바꾸면 출처가 user가 된다."""
    activity = service.update_activity(db, principal.user_id, pet_id, activity_id, body, today)
    return service.to_out(db, activity)


@router.delete("/{activity_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_activity(
    pet_id: uuid.UUID, activity_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> Response:
    """활동 삭제. 연결된 사진은 사진첩에 남는다."""
    service.delete_activity(db, principal.user_id, pet_id, activity_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
