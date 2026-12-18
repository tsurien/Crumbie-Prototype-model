"""Authenticated notification inbox and preferences."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES
from app.core.security import CurrentPrincipal
from app.notifications import service
from app.notifications.schemas import NotificationOut, NotificationPage, SettingsOut, UnreadCount

DbSession = Annotated[Session, Depends(get_db)]
router = APIRouter(prefix="/api/v1", tags=["notifications"], responses=ERROR_RESPONSES)


@router.get("/notifications", response_model=NotificationPage)
def list_inbox(
    principal: CurrentPrincipal,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> NotificationPage:
    return service.list_notifications(db, principal.user_id, limit, cursor)


@router.get("/notifications/unread-count", response_model=UnreadCount)
def count_unread(principal: CurrentPrincipal, db: DbSession) -> UnreadCount:
    return UnreadCount(count=service.unread_count(db, principal.user_id))


@router.post("/notifications/read-all", status_code=204)
def read_all(principal: CurrentPrincipal, db: DbSession) -> Response:
    service.mark_all_read(db, principal.user_id)
    return Response(status_code=204)


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def read_one(
    notification_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> NotificationOut:
    return service.mark_read(db, principal.user_id, notification_id)


@router.get("/notification-settings", response_model=SettingsOut)
def get_preferences(principal: CurrentPrincipal, db: DbSession) -> SettingsOut:
    return service.get_settings(db, principal.user_id)


@router.put("/notification-settings", response_model=SettingsOut)
def put_preferences(body: SettingsOut, principal: CurrentPrincipal, db: DbSession) -> SettingsOut:
    return service.save_settings(db, principal.user_id, body)
