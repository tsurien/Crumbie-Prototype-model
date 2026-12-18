"""Pure age rules (Q-06, Q-07) and the business-date (KST) helper."""

from datetime import UTC, date, datetime

import pytest

from app.core.timeutil import business_date
from app.pets.age import (
    AgeUnit,
    display_age,
    entered_age_today,
    full_months_between,
    is_consistent,
)


@pytest.mark.parametrize(
    ("start", "end", "months"),
    [
        (date(2026, 1, 15), date(2026, 1, 15), 0),
        (date(2026, 1, 15), date(2026, 2, 14), 0),
        (date(2026, 1, 15), date(2026, 2, 15), 1),
        (date(2025, 12, 31), date(2026, 1, 1), 0),
        # born on the 31st: the month completes on the 1st of the following month
        (date(2026, 1, 31), date(2026, 2, 28), 0),
        (date(2026, 1, 31), date(2026, 3, 1), 1),
        (date(2026, 1, 31), date(2026, 3, 31), 2),
        # leap day: one year completes on Mar 1 in a common year
        (date(2024, 2, 29), date(2025, 2, 28), 11),
        (date(2024, 2, 29), date(2025, 3, 1), 12),
        (date(2024, 2, 29), date(2028, 2, 29), 48),
        # end before start
        (date(2026, 5, 1), date(2026, 4, 1), 0),
    ],
)
def test_full_months_between(start: date, end: date, months: int) -> None:
    assert full_months_between(start, end) == months


def test_display_from_birth_uses_months_under_one_year() -> None:
    shown = display_age(
        birth_date=date(2026, 7, 17),
        age_value=0,
        age_unit=AgeUnit.MONTH,
        reference_date=date(2026, 7, 20),
        today=date(2026, 12, 17),
    )
    assert (shown.value, shown.unit, shown.text) == (5, AgeUnit.MONTH, "5개월")


def test_display_from_birth_switches_to_years_at_twelve_months() -> None:
    kwargs = {"age_value": 0, "age_unit": AgeUnit.MONTH, "reference_date": date(2025, 12, 17)}
    before = display_age(birth_date=date(2025, 12, 18), today=date(2026, 12, 17), **kwargs)
    after = display_age(birth_date=date(2025, 12, 17), today=date(2026, 12, 17), **kwargs)
    assert before.text == "11개월"
    assert after.text == "1세"


def test_display_mock_pet() -> None:
    # frontend mock: 초코, born 2023-04-02, shown on 2026-12-10 as 3세
    shown = display_age(
        birth_date=date(2023, 4, 2),
        age_value=3,
        age_unit=AgeUnit.YEAR,
        reference_date=date(2026, 10, 1),
        today=date(2026, 12, 10),
    )
    assert shown.text == "3세"


def test_display_without_birth_months_move_forward() -> None:
    # entered "3개월" on 2026-10-01 -> 5개월 on 2026-12-17
    shown = display_age(
        birth_date=None,
        age_value=3,
        age_unit=AgeUnit.MONTH,
        reference_date=date(2026, 10, 1),
        today=date(2026, 12, 17),
    )
    assert shown.text == "5개월"


def test_display_without_birth_months_roll_into_years() -> None:
    shown = display_age(
        birth_date=None,
        age_value=10,
        age_unit=AgeUnit.MONTH,
        reference_date=date(2026, 1, 10),
        today=date(2026, 12, 17),
    )
    assert shown.text == "1세"  # 10 + 11 = 21 months


def test_display_without_birth_years_count_full_years_only() -> None:
    kwargs = {"birth_date": None, "age_value": 3, "age_unit": AgeUnit.YEAR}
    assert display_age(reference_date=date(2026, 3, 1), today=date(2027, 2, 28), **kwargs).text == (
        "3세"
    )
    assert display_age(reference_date=date(2026, 3, 1), today=date(2027, 3, 1), **kwargs).text == (
        "4세"
    )


def test_entered_age_today() -> None:
    assert entered_age_today(2, AgeUnit.MONTH, date(2026, 10, 1), date(2026, 12, 1)) == 4
    assert entered_age_today(2, AgeUnit.YEAR, date(2024, 10, 1), date(2026, 12, 1)) == 4


@pytest.mark.parametrize(
    ("birth", "value", "unit", "ok"),
    [
        (date(2023, 4, 2), 3, AgeUnit.YEAR, True),
        (date(2023, 4, 2), 2, AgeUnit.YEAR, True),  # within 1
        (date(2023, 4, 2), 4, AgeUnit.YEAR, True),  # within 1
        (date(2023, 4, 2), 5, AgeUnit.YEAR, False),
        (date(2026, 7, 17), 5, AgeUnit.MONTH, True),
        (date(2026, 7, 17), 7, AgeUnit.MONTH, False),
        (date(2026, 7, 17), 0, AgeUnit.YEAR, True),
    ],
)
def test_birth_and_entered_age_consistency(
    birth: date, value: int, unit: AgeUnit, ok: bool
) -> None:
    today = date(2026, 12, 17)
    assert is_consistent(birth, value, unit, today, today) is ok


@pytest.mark.parametrize(
    ("utc_moment", "expected"),
    [
        (datetime(2026, 12, 16, 14, 59, 59, tzinfo=UTC), date(2026, 12, 16)),  # 23:59:59 KST
        (datetime(2026, 12, 16, 15, 0, 0, tzinfo=UTC), date(2026, 12, 17)),  # 00:00:00 KST
    ],
)
def test_business_date_is_korea_time(utc_moment: datetime, expected: date) -> None:
    assert business_date(utc_moment, "Asia/Seoul") == expected
