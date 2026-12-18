"""Pet age rules as pure functions (DECISIONS.md Q-06, Q-07, S4-*).

- With a birth date: age = full months from birth to today.
- Without: entered age + full months (or years) elapsed since the date it was entered.
- Under 12 months shows "N개월", otherwise "N살" (floor of months / 12).
- A month is complete on the same day-of-month; when that day does not exist (born on the
  31st, or Feb 29 in a common year) it completes on the 1st of the next month, as in the
  civil-law period rule. So a Feb 29 pet turns one on Mar 1 in common years.
"""

import calendar
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

MONTHS_PER_YEAR = 12
MAX_YEARS = 40
MAX_MONTHS = MAX_YEARS * MONTHS_PER_YEAR


class AgeUnit(StrEnum):
    YEAR = "year"
    MONTH = "month"


@dataclass(frozen=True)
class DisplayAge:
    value: int
    unit: AgeUnit
    text: str


def _add_months(start: date, months: int) -> date:
    month_index = start.month - 1 + months
    year = start.year + month_index // MONTHS_PER_YEAR
    month = month_index % MONTHS_PER_YEAR + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def full_months_between(start: date, end: date) -> int:
    """Completed months, using the target month's last day when the original day is absent."""
    if end < start:
        return 0
    months = (end.year - start.year) * MONTHS_PER_YEAR + (end.month - start.month)
    if end < _add_months(start, months):
        months -= 1
    return max(months, 0)


def full_years_between(start: date, end: date) -> int:
    return full_months_between(start, end) // MONTHS_PER_YEAR


def _from_months(months: int) -> DisplayAge:
    if months < MONTHS_PER_YEAR:
        return DisplayAge(months, AgeUnit.MONTH, f"{months}개월")
    years = months // MONTHS_PER_YEAR
    return DisplayAge(years, AgeUnit.YEAR, f"{years}살")


def entered_age_today(age_value: int, age_unit: AgeUnit, reference_date: date, today: date) -> int:
    """Entered age moved forward to today, in the entered unit."""
    if age_unit == AgeUnit.MONTH:
        return age_value + full_months_between(reference_date, today)
    return age_value + full_years_between(reference_date, today)


def display_age(
    *,
    birth_date: date | None,
    age_value: int,
    age_unit: AgeUnit,
    reference_date: date,
    today: date,
) -> DisplayAge:
    if birth_date is not None:
        return _from_months(full_months_between(birth_date, today))
    if age_unit == AgeUnit.MONTH:
        months = entered_age_today(age_value, age_unit, reference_date, today)
        if months < MONTHS_PER_YEAR:
            return DisplayAge(months, AgeUnit.MONTH, f"약 {months}개월")
        years = months // MONTHS_PER_YEAR
        return DisplayAge(years, AgeUnit.YEAR, f"약 {years}살")
    years = entered_age_today(age_value, age_unit, reference_date, today)
    return DisplayAge(years, AgeUnit.YEAR, f"약 {years}살")


def age_from_birth(birth_date: date, unit: AgeUnit, today: date) -> int:
    months = full_months_between(birth_date, today)
    return months if unit == AgeUnit.MONTH else months // MONTHS_PER_YEAR


def is_consistent(
    birth_date: date, age_value: int, age_unit: AgeUnit, reference_date: date, today: date
) -> bool:
    """Q-07: birth date and entered age may differ by at most 1 in the entered unit."""
    expected = age_from_birth(birth_date, age_unit, today)
    entered = entered_age_today(age_value, age_unit, reference_date, today)
    return abs(expected - entered) <= 1
