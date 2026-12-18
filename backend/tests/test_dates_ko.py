"""Korean date / time-of-day resolution in Asia/Seoul (step 6)."""

from datetime import date, time

import pytest

from app.core.dates_ko import (
    DateStatus,
    TimeOfDay,
    parse_clock,
    resolve_date,
    resolve_time_of_day,
    time_of_day_for_clock,
)

TODAY = date(2026, 12, 17)  # Thursday


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("오늘", date(2026, 12, 17)),
        ("아까", date(2026, 12, 17)),
        ("어제 저녁", date(2026, 12, 16)),
        ("어젯밤", date(2026, 12, 16)),
        ("그저께", date(2026, 12, 15)),
        ("그제", date(2026, 12, 15)),
        ("그끄저께", date(2026, 12, 14)),
        ("3일 전", date(2026, 12, 14)),
        ("이틀 전", date(2026, 12, 15)),
        ("토요일", date(2026, 12, 12)),
        ("목요일", date(2026, 12, 17)),
        ("지난 목요일", date(2026, 12, 10)),
        ("지난주 월요일", date(2026, 12, 7)),
        ("이번 주 월요일", date(2026, 12, 14)),
        ("12월 3일", date(2026, 12, 3)),
        ("12/3", date(2026, 12, 3)),
        ("2026-11-30", date(2026, 11, 30)),
        ("2025년 12월 31일", date(2025, 12, 31)),
        ("내일", date(2026, 12, 18)),  # resolved; the caller rejects future dates
        ("12월 20일", date(2026, 12, 20)),
    ],
)
def test_resolves_one_day(text: str, expected: date) -> None:
    result = resolve_date(text, TODAY)
    assert result.status == DateStatus.OK
    assert result.value == expected


@pytest.mark.parametrize(
    "text", ["며칠 전", "주말", "지난주", "엊그제", "어제랑 오늘", "2월 30일", "최근", "지난달"]
)
def test_vague_or_conflicting_is_ambiguous(text: str) -> None:
    assert resolve_date(text, TODAY).status == DateStatus.AMBIGUOUS


@pytest.mark.parametrize("text", [None, "", "그냥", "공원에서"])
def test_no_date_words(text: str | None) -> None:
    assert resolve_date(text, TODAY).status == DateStatus.UNKNOWN


def test_new_year_boundary() -> None:
    assert resolve_date("어제", date(2027, 1, 1)).value == date(2026, 12, 31)
    assert resolve_date("12월 31일", date(2027, 1, 1)).value == date(2027, 12, 31)  # future


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("아침", TimeOfDay.MORNING),
        ("오전", TimeOfDay.MORNING),
        ("점심", TimeOfDay.AFTERNOON),
        ("오후", TimeOfDay.AFTERNOON),
        ("저녁", TimeOfDay.EVENING),
        ("밤", TimeOfDay.EVENING),
        ("아침이랑 저녁", None),
        ("", None),
        (None, None),
    ],
)
def test_time_of_day(text: str | None, expected: TimeOfDay | None) -> None:
    assert resolve_time_of_day(text) == expected


def test_clock() -> None:
    assert parse_clock("15:00") == time(15, 0)
    assert parse_clock("7:05") == time(7, 5)
    assert parse_clock("25:00") is None
    assert parse_clock("3시") is None
    assert time_of_day_for_clock(time(9)) == TimeOfDay.MORNING
    assert time_of_day_for_clock(time(15)) == TimeOfDay.AFTERNOON
    assert time_of_day_for_clock(time(21)) == TimeOfDay.EVENING
    assert time_of_day_for_clock(time(1)) == TimeOfDay.EVENING
