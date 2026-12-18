"""Repeat rules: RFC 5545 RRULE strings, expanded in Asia/Seoul local time (D-13).

Only a small, safe subset is accepted: FREQ (daily/weekly/monthly/yearly), INTERVAL, BYDAY (weekly),
UNTIL and COUNT. `DTSTART` is the schedule's local start time and is never part of the string.

Two product rules differ from the bare RFC (DECISIONS.md S12-01):
- A monthly rule on day 29~31 falls on the LAST day of shorter months instead of skipping them.
- A yearly rule on Feb 29 falls on Feb 28 in common years.
"""

import calendar
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr

from app.core.errors import AppError

ALLOWED_KEYS = {"FREQ", "INTERVAL", "BYDAY", "UNTIL", "COUNT"}
FREQS = {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}
WEEKDAY_CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
WEEKDAY_KO = {"MO": "월", "TU": "화", "WE": "수", "TH": "목", "FR": "금", "SA": "토", "SU": "일"}
MAX_INTERVAL = 52
MAX_COUNT = 1000


def _bad(message: str = "반복 규칙이 올바르지 않아요.") -> AppError:
    return AppError(422, "invalid_rrule", message)


def parse(rrule: str) -> dict[str, str]:
    """Validate and normalize into KEY->value pairs. Raises 422 invalid_rrule."""
    text = rrule.strip().removeprefix("RRULE:")
    parts: dict[str, str] = {}
    for chunk in text.split(";"):
        key, sep, value = chunk.partition("=")
        key = key.strip().upper()
        if not sep or not value.strip() or key not in ALLOWED_KEYS or key in parts:
            raise _bad()
        parts[key] = value.strip().upper()
    if parts.get("FREQ") not in FREQS:
        raise _bad()
    try:
        interval = int(parts.get("INTERVAL", "1"))
        count = int(parts["COUNT"]) if "COUNT" in parts else None
    except ValueError as exc:
        raise _bad() from exc
    if not 1 <= interval <= MAX_INTERVAL or (count is not None and not 1 <= count <= MAX_COUNT):
        raise _bad()
    if "COUNT" in parts and "UNTIL" in parts:
        raise _bad("횟수와 종료일은 함께 쓸 수 없어요.")
    if "BYDAY" in parts:
        days = parts["BYDAY"].split(",")
        if parts["FREQ"] != "WEEKLY" or not all(d in WEEKDAY_CODES for d in days):
            raise _bad()
        parts["BYDAY"] = ",".join(sorted(set(days), key=WEEKDAY_CODES.index))
    if "UNTIL" in parts:
        parts["UNTIL"] = _until_local(parts["UNTIL"]).strftime("%Y%m%dT%H%M%S")
    parts["INTERVAL"] = str(interval)
    return parts


def _until_local(value: str) -> datetime:
    """UNTIL as naive Seoul time. Accepts YYYYMMDD, YYYYMMDDTHHMMSS and ...Z (UTC)."""
    try:
        if len(value) == 8:
            return datetime.strptime(value, "%Y%m%d").replace(hour=23, minute=59, second=59)
        if value.endswith("Z"):
            utc = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            return utc.astimezone(ZoneInfo("Asia/Seoul")).replace(tzinfo=None)
        return datetime.strptime(value, "%Y%m%dT%H%M%S")
    except ValueError as exc:
        raise _bad() from exc


def normalize(rrule: str) -> str:
    parts = parse(rrule)
    order = ["FREQ", "INTERVAL", "BYDAY", "COUNT", "UNTIL"]
    return ";".join(f"{k}={parts[k]}" for k in order if k in parts)


def _clamped(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _manual(parts: dict[str, str], start: datetime) -> Iterator[datetime]:
    """Monthly (and Feb 29 yearly) rules with day clamping. `start` is naive local time."""
    interval = int(parts["INTERVAL"])
    yearly = parts["FREQ"] == "YEARLY"
    step = 12 * interval if yearly else interval
    index = 0
    while True:
        total = start.year * 12 + (start.month - 1) + index * step
        day = _clamped(total // 12, total % 12 + 1, start.day)
        yield datetime.combine(day, start.time())
        index += 1


def _uses_manual(parts: dict[str, str], start: datetime) -> bool:
    if parts["FREQ"] == "MONTHLY":
        return start.day > 28
    return parts["FREQ"] == "YEARLY" and (start.month, start.day) == (2, 29)


def occurrences(
    rrule: str | None, start: datetime, window_from: datetime, window_to: datetime
) -> list[datetime]:
    """Naive-local start times inside [window_from, window_to]. `start` is naive local time."""
    if rrule is None:
        return [start] if window_from <= start <= window_to else []
    parts = parse(rrule)
    until = datetime.strptime(parts["UNTIL"], "%Y%m%dT%H%M%S") if "UNTIL" in parts else None
    count = int(parts["COUNT"]) if "COUNT" in parts else None
    if _uses_manual(parts, start):
        source: Iterator[datetime] = _manual(parts, start)
    else:
        rule = rrulestr(normalize(rrule), dtstart=start)
        source = iter(rule)
    found: list[datetime] = []
    for index, moment in enumerate(source):
        if (count is not None and index >= count) or (until and moment > until):
            break
        if moment > window_to:
            break
        if moment >= window_from:
            found.append(moment)
    return found


def count_before(rrule: str | None, start: datetime, before: datetime) -> int:
    """How many occurrences of the series start earlier than `before`."""
    if rrule is None:
        return 1 if start < before else 0
    return len(occurrences(rrule, start, start, before - timedelta(seconds=1)))


def with_until(rrule: str, last_moment: datetime) -> str:
    """The same rule ending at `last_moment` (naive local). COUNT is replaced by UNTIL."""
    parts = parse(rrule)
    parts.pop("COUNT", None)
    parts["UNTIL"] = last_moment.strftime("%Y%m%dT%H%M%S")
    return normalize(";".join(f"{k}={v}" for k, v in parts.items()))


def with_count(rrule: str, count: int) -> str:
    parts = parse(rrule)
    parts.pop("UNTIL", None)
    parts["COUNT"] = str(count)
    return normalize(";".join(f"{k}={v}" for k, v in parts.items()))


def has_count(rrule: str | None) -> int | None:
    if rrule is None:
        return None
    parts = parse(rrule)
    return int(parts["COUNT"]) if "COUNT" in parts else None


def describe(rrule: str | None, start: datetime) -> str | None:
    """Korean one-liner for screens, e.g. "매주 토요일", "매월 10일"."""
    if rrule is None:
        return None
    parts = parse(rrule)
    interval = int(parts["INTERVAL"])
    freq = parts["FREQ"]
    if freq == "DAILY":
        text = "매일" if interval == 1 else f"{interval}일마다"
    elif freq == "WEEKLY":
        days = parts.get("BYDAY", WEEKDAY_CODES[start.weekday()]).split(",")
        names = "·".join(WEEKDAY_KO[d] for d in days)
        text = f"매주 {names}요일" if interval == 1 else f"{interval}주마다 {names}요일"
    elif freq == "MONTHLY":
        text = f"매월 {start.day}일" if interval == 1 else f"{interval}개월마다 {start.day}일"
    else:
        text = f"매년 {start.month}월 {start.day}일" if interval == 1 else f"{interval}년마다"
    return text


def local_start(moment: datetime, timezone: str) -> datetime:
    """Aware -> naive local time."""
    return moment.astimezone(ZoneInfo(timezone)).replace(tzinfo=None)


def to_aware(moment: datetime, timezone: str) -> datetime:
    return moment.replace(tzinfo=ZoneInfo(timezone))


def day_start(day: date, timezone: str) -> datetime:
    return datetime.combine(day, time.min, tzinfo=ZoneInfo(timezone))
