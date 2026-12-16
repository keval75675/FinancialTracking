"""
Pure date maths for recurring transactions (no database access).

Occurrence N is always calculated from the schedule anchor - never from
the previous occurrence - so month end dates do not drift:
31 Jan -> 28 Feb -> 31 Mar (and not 31 Jan -> 28 Feb -> 28 Mar).
"""
from calendar import monthrange
from datetime import date, timedelta
from typing import Optional

from dateutil.relativedelta import relativedelta

from app.constants.recurring_transaction import RecurringFrequency


def clamp_day(year: int, month: int, day: int) -> date:
    """Builds a date, moving day 29 / 30 / 31 to the last day of shorter months."""
    last_day = monthrange(year, month)[1]
    return date(year, month, min(day, last_day))


def is_month_based(frequency: str) -> bool:
    return frequency in RecurringFrequency.MONTHS_PER_PERIOD


def _day_step(frequency: str, interval_count: int) -> int:
    if frequency == RecurringFrequency.WEEKLY:
        return 7 * interval_count
    return interval_count


def _month_step(frequency: str, interval_count: int) -> int:
    return RecurringFrequency.MONTHS_PER_PERIOD[frequency] * interval_count


def first_occurrence(
    start_date: date,
    frequency: str,
    interval_count: int = 1,
    day_of_month: Optional[int] = None,
    day_of_week: Optional[int] = None,
) -> date:
    """
    First date on / after start_date that matches the schedule.

    The schedule is anchored on the period (week / month) of start_date:
    occurrences fall on the chosen day of that period and of every N-th
    period after it. When the chosen day is already before start_date in
    the first period, the first occurrence is one full step later, e.g.
    QUARTERLY on the 15th starting 20 Jan -> 15 Apr (15 Jan has passed).

    - DAILY: start_date
    - WEEKLY: `day_of_week` (0 = Monday) of the start week
    - Month based: `day_of_month` of the start month
    """
    interval_count = max(int(interval_count or 1), 1)

    if frequency == RecurringFrequency.WEEKLY:
        if day_of_week is None:
            return start_date
        candidate = start_date + timedelta(days=day_of_week - start_date.weekday())
        if candidate >= start_date:
            return candidate
        return candidate + timedelta(days=_day_step(frequency, interval_count))

    if is_month_based(frequency):
        day = day_of_month or start_date.day
        candidate = clamp_day(start_date.year, start_date.month, day)
        if candidate >= start_date:
            return candidate
        next_period = date(start_date.year, start_date.month, 1) + relativedelta(
            months=_month_step(frequency, interval_count)
        )
        return clamp_day(next_period.year, next_period.month, day)

    return start_date


def occurrence_at(
    index: int,
    start_date: date,
    frequency: str,
    interval_count: int = 1,
    day_of_month: Optional[int] = None,
    day_of_week: Optional[int] = None,
) -> date:
    """Date of occurrence number `index` (0 = first occurrence)."""
    first = first_occurrence(
        start_date,
        frequency,
        interval_count,
        day_of_month,
        day_of_week,
    )

    if is_month_based(frequency):
        day = day_of_month or start_date.day
        period = date(first.year, first.month, 1) + relativedelta(
            months=_month_step(frequency, interval_count) * index
        )
        return clamp_day(period.year, period.month, day)

    return first + timedelta(days=_day_step(frequency, interval_count) * index)


def _first_index_after(
    after: date,
    start_date: date,
    frequency: str,
    interval_count: int,
    day_of_month: Optional[int],
    day_of_week: Optional[int],
) -> int:
    """Index of the first occurrence strictly after `after` (jumps, no full scan)."""
    first = first_occurrence(
        start_date,
        frequency,
        interval_count,
        day_of_month,
        day_of_week,
    )
    if first > after:
        return 0

    if is_month_based(frequency):
        months = (after.year - first.year) * 12 + (after.month - first.month)
        index = months // _month_step(frequency, interval_count)
        # at most a couple of steps forward
        while occurrence_at(
            index,
            start_date,
            frequency,
            interval_count,
            day_of_month,
            day_of_week,
        ) <= after:
            index += 1
        return index

    return (after - first).days // _day_step(frequency, interval_count) + 1


def get_occurrences(
    start_date: date,
    frequency: str,
    interval_count: int = 1,
    day_of_month: Optional[int] = None,
    day_of_week: Optional[int] = None,
    end_date: Optional[date] = None,
    after: Optional[date] = None,
    limit: int = 1,
) -> list[date]:
    """
    Up to `limit` occurrence dates in ascending order.

    after    - only dates strictly after this date (e.g. the last run date)
    end_date - no dates after this date (inclusive bound)
    """
    interval_count = max(int(interval_count or 1), 1)

    index = 0
    if after is not None:
        index = _first_index_after(
            after,
            start_date,
            frequency,
            interval_count,
            day_of_month,
            day_of_week,
        )

    dates = []
    while len(dates) < limit:
        occurrence = occurrence_at(
            index,
            start_date,
            frequency,
            interval_count,
            day_of_month,
            day_of_week,
        )
        if end_date is not None and occurrence > end_date:
            break
        dates.append(occurrence)
        index += 1

    return dates


def get_next_occurrence(
    start_date: date,
    frequency: str,
    interval_count: int = 1,
    day_of_month: Optional[int] = None,
    day_of_week: Optional[int] = None,
    end_date: Optional[date] = None,
    after: Optional[date] = None,
) -> Optional[date]:
    """First occurrence strictly after `after` (or the very first one), None when ended."""
    dates = get_occurrences(
        start_date,
        frequency,
        interval_count,
        day_of_month,
        day_of_week,
        end_date,
        after,
        limit=1,
    )
    return dates[0] if dates else None
