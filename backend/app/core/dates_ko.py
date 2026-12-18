"""Resolve Korean date and time-of-day expressions in the business time zone (step 6).

The LLM only copies the user's own words ("어제 저녁", "지난 토요일"); turning them into real
dates is done here, deterministically, against "today" in Asia/Seoul (ARCHITECTURE.md 5장).
Nothing is guessed: vague words ("며칠 전", "주말", "지난주") are reported as ambiguous so the
caller can ask the user.
"""

import re
from dataclasses import dataclass
from datetime import date, time, timedelta
from enum import StrEnum


class DateStatus(StrEnum):
    OK = "ok"
    AMBIGUOUS = "ambiguous"  # vague or conflicting words: ask the user
    UNKNOWN = "unknown"  # no date words found in the text


@dataclass(frozen=True)
class DateResolution:
    status: DateStatus
    value: date | None = None


class TimeOfDay(StrEnum):
    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"


TIME_OF_DAY_LABEL = {
    TimeOfDay.MORNING: "아침",
    TimeOfDay.AFTERNOON: "오후",
    TimeOfDay.EVENING: "저녁",
}

_WEEKDAYS = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
_NATIVE_DAYS = {"하루": 1, "이틀": 2, "사흘": 3, "나흘": 4, "닷새": 5, "엿새": 6, "이레": 7}

_ISO = re.compile(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*일?")
_MONTH_DAY = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_SLASH = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
_DAYS_AGO = re.compile(r"(\d{1,3})\s*일\s*(?:전|前)")
_NATIVE_AGO = re.compile(r"(하루|이틀|사흘|나흘|닷새|엿새|이레)\s*전")
_WEEKDAY = re.compile(
    r"(?P<prefix>지난\s*주|저번\s*주|지난주|저번주|이번\s*주|이번주|다음\s*주|다음주|지난|저번)?"
    r"\s*(?P<day>[월화수목금토일])요일"
)
_RELATIVE = [
    (re.compile(r"그끄저께|그끄제"), -3),
    (re.compile(r"그저께|그제(?!서)"), -2),
    (re.compile(r"어제|어저께|어젯밤|간밤"), -1),
    (re.compile(r"오늘|금일|아까|방금|조금 전|좀 전|오늘밤"), 0),
    (re.compile(r"내일"), 1),
    (re.compile(r"모레"), 2),
]
# Words that name a period, not a day. If no exact day is also given, the date is ambiguous.
_VAGUE = re.compile(
    r"엊그제|며칠\s*전|얼마\s*전|최근|요즘|요새|주말|지난\s*주|저번\s*주|이번\s*주|지난\s*달|"
    r"저번\s*달|이번\s*달|다음\s*주|예전에|옛날에|언젠가"
)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _weekday_date(prefix: str, weekday: int, today: date) -> date:
    prefix = prefix.replace(" ", "")
    monday = today - timedelta(days=today.weekday())
    if prefix in ("지난주", "저번주"):
        return monday - timedelta(days=7) + timedelta(days=weekday)
    if prefix == "이번주":
        return monday + timedelta(days=weekday)
    if prefix == "다음주":
        return monday + timedelta(days=7 + weekday)
    delta = (today.weekday() - weekday) % 7
    if prefix in ("지난", "저번") and delta == 0:
        delta = 7  # "지난 토요일" said on a Saturday means a week ago
    return today - timedelta(days=delta)


def resolve_date(text: str | None, today: date) -> DateResolution:
    """Find exactly one concrete day in `text`. Several different days count as ambiguous."""
    if not text or not text.strip():
        return DateResolution(DateStatus.UNKNOWN)
    found: set[date] = set()
    invalid = False
    rest = text

    for match in _ISO.finditer(rest):
        value = _safe_date(int(match[1]), int(match[2]), int(match[3]))
        invalid |= value is None
        if value:
            found.add(value)
    rest = _ISO.sub(" ", rest)
    for pattern in (_MONTH_DAY, _SLASH):
        for match in pattern.finditer(rest):
            # The current year is assumed; a resulting future date is caught by the caller.
            value = _safe_date(today.year, int(match[1]), int(match[2]))
            invalid |= value is None
            if value:
                found.add(value)
        rest = pattern.sub(" ", rest)
    for match in _DAYS_AGO.finditer(rest):
        found.add(today - timedelta(days=int(match[1])))
    rest = _DAYS_AGO.sub(" ", rest)
    for match in _NATIVE_AGO.finditer(rest):
        found.add(today - timedelta(days=_NATIVE_DAYS[match[1]]))
    rest = _NATIVE_AGO.sub(" ", rest)
    for match in _WEEKDAY.finditer(rest):
        found.add(_weekday_date(match["prefix"] or "", _WEEKDAYS[match["day"]], today))
    rest = _WEEKDAY.sub(" ", rest)
    vague = bool(_VAGUE.search(rest))
    rest = _VAGUE.sub(" ", rest)
    for pattern, offset in _RELATIVE:
        if pattern.search(rest):
            found.add(today + timedelta(days=offset))
        rest = pattern.sub(" ", rest)

    if invalid or len(found) > 1:
        return DateResolution(DateStatus.AMBIGUOUS)
    if len(found) == 1:
        return DateResolution(DateStatus.OK, found.pop())
    if vague:
        return DateResolution(DateStatus.AMBIGUOUS)
    return DateResolution(DateStatus.UNKNOWN)


_TIME_WORDS = [
    (re.compile(r"새벽|아침|오전|출근\s*전"), TimeOfDay.MORNING),
    (re.compile(r"점심|낮|오후"), TimeOfDay.AFTERNOON),
    (re.compile(r"저녁|밤|퇴근\s*후|자기\s*전"), TimeOfDay.EVENING),
]


def resolve_time_of_day(text: str | None) -> TimeOfDay | None:
    """Morning / afternoon / evening only when the words say so; otherwise None (FR-026)."""
    if not text:
        return None
    hits = {value for pattern, value in _TIME_WORDS if pattern.search(text)}
    return hits.pop() if len(hits) == 1 else None


def time_of_day_for_clock(value: time) -> TimeOfDay:
    if 4 <= value.hour < 12:
        return TimeOfDay.MORNING
    if 12 <= value.hour < 18:
        return TimeOfDay.AFTERNOON
    return TimeOfDay.EVENING


_CLOCK = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def parse_clock(value: str | None) -> time | None:
    """'HH:MM' (24h) from the extractor, or None."""
    if not value:
        return None
    match = _CLOCK.match(value.strip())
    return time(int(match[1]), int(match[2])) if match else None
