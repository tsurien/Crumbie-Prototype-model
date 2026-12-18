"""Business-time helpers. Storage is UTC; "today", "yesterday", "this week" are Asia/Seoul.

Windows has no system time zone database, so the `tzdata` package is a dependency.
"""

from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.core.models import utcnow


def business_date(moment: datetime, timezone: str) -> date:
    """Calendar date of `moment` (timezone-aware) in the business time zone."""
    return moment.astimezone(ZoneInfo(timezone)).date()


def get_today(settings: Annotated[Settings, Depends(get_settings)]) -> date:
    """FastAPI dependency: today's date in the business time zone. Override in tests."""
    return business_date(utcnow(), settings.business_timezone)


Today = Annotated[date, Depends(get_today)]


def get_now() -> datetime:
    """FastAPI dependency: the current moment (UTC). Override in tests."""
    return utcnow()


Now = Annotated[datetime, Depends(get_now)]
