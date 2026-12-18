"""Public notification API contracts."""

import uuid
from datetime import date as Date
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Target(BaseModel):
    type: Literal["occurrence", "message"]
    id: uuid.UUID
    date: Date | None = None


class NotificationOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    notify_at: datetime
    read_at: datetime | None
    email_status: Literal["none", "pending", "sent", "failed", "cancelled"]
    target: Target


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    next_cursor: str | None


class UnreadCount(BaseModel):
    count: int


class SettingsOut(BaseModel):
    default_reminder: Literal["06:00"] = "06:00"
    email_enabled: bool
