"""
Pure date maths for budget periods (no database access).

Periods are anchored on the budget start date and period N is always
calculated from that anchor - never from the previous period - so month
end dates do not drift:
31 Jan -> 28 Feb -> 31 Mar (and not 31 Jan -> 28 Feb -> 28 Mar).

Periods never overlap and leave no gaps: every period ends the day before
the next one starts.
"""
from calendar import monthrange
from datetime import date, timedelta
from typing import Optional

from dateutil.relativedelta import relativedelta

from app.constants.budget import BudgetPeriodType


def months_per_period(period_type: str) -> int:
    return BudgetPeriodType.MONTHS_PER_PERIOD[period_type]


def period_start(start_date: date, period_type: str, index: int) -> date:
    """Start date of period `index` (0 = first period)."""
    return start_date + relativedelta(
        months=months_per_period(period_type) * index
    )


def period_index(start_date: date, period_type: str, value: date) -> int:
    """
    Index of the period `value` falls in. Negative when `value` is before
    the budget start date.
    """
    step = months_per_period(period_type)
    months = (value.year - start_date.year) * 12 + value.month - start_date.month
    index = months // step

    # The estimate starts in the month of `value`, or earlier. When the
    # anchor day (e.g. the 25th) is after the day of `value`, the period
    # started one step earlier.
    if period_start(start_date, period_type, index) > value:
        index -= 1
    return index


def get_period(
    start_date: date,
    period_type: str,
    index: int,
    end_date: Optional[date] = None,
) -> tuple[date, date]:
    """
    (first day, last day) of period `index`. The last period of a budget
    with an end date is cut off at that end date.
    """
    first = period_start(start_date, period_type, index)
    last = period_start(start_date, period_type, index + 1) - timedelta(days=1)
    if end_date is not None and end_date < last:
        last = end_date
    return first, last


def get_period_for_date(
    start_date: date,
    period_type: str,
    value: date,
    end_date: Optional[date] = None,
) -> Optional[tuple[int, date, date]]:
    """
    (index, first day, last day) of the period containing `value`.
    None when `value` is outside the budget (before start / after end).
    """
    if value < start_date:
        return None
    if end_date is not None and value > end_date:
        return None

    index = period_index(start_date, period_type, value)
    first, last = get_period(start_date, period_type, index, end_date)
    return index, first, last


def is_full_month_range(first: date, last: date) -> bool:
    return first.day == 1 and last.day == monthrange(last.year, last.month)[1]


def period_label(first: date, last: date) -> str:
    """
    Human friendly period name:
    - calendar month        "Apr 2025"
    - whole months          "Apr 2025 - Mar 2026"
    - anything else         "25 Jan 2025 - 24 Feb 2025"
    """
    if is_full_month_range(first, last):
        if (first.year, first.month) == (last.year, last.month):
            return first.strftime("%b %Y")
        return f"{first.strftime('%b %Y')} - {last.strftime('%b %Y')}"

    return f"{first.strftime('%d %b %Y')} - {last.strftime('%d %b %Y')}"


def previous_full_months(as_of: date, months: int) -> tuple[date, date]:
    """
    (first day, last day) of the `months` complete calendar months before
    the month of `as_of`, e.g. 3 months as of 15 May -> 1 Feb - 30 Apr.
    """
    current_month = date(as_of.year, as_of.month, 1)
    first = current_month - relativedelta(months=months)
    last = current_month - timedelta(days=1)
    return first, last
