"""
Pure date maths for the financial overview (no database access).

- Report periods (THIS_MONTH, FY_TO_DATE, ...) are resolved from `today`
  and the financial year start month of the user. "To date" periods end
  today, so they are compared like for like (1 - 15 Nov vs 1 - 15 Oct).
- Ranges are moved by whole months from their own dates, so month end
  dates do not drift: a range of whole months stays whole months
  (1 - 30 Apr -> 1 - 31 Mar) and 31 Mar -> 28 Feb.
- Trend buckets (day / week / month / quarter) cover the range without
  gaps; the first and last bucket are cut off at the range.
"""
from bisect import bisect_right
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from app.constants.financial_overview import (
    AUTO_DAY_MAX_DAYS,
    AUTO_MONTH_MAX_MONTHS,
    AUTO_WEEK_MAX_DAYS,
    MAX_TREND_BUCKETS,
    CompareMode,
    Granularity,
    ReportPeriod,
)
from app.utils.budget_period import period_label

ONE_DAY = timedelta(days=1)

# Months per bucket
BUCKET_MONTHS = {
    Granularity.MONTH: 1,
    Granularity.QUARTER: 3,
}

# Months of the "last N months" periods (this month included)
LAST_MONTHS = {
    ReportPeriod.LAST_3_MONTHS: 3,
    ReportPeriod.LAST_6_MONTHS: 6,
    ReportPeriod.LAST_12_MONTHS: 12,
}


# -----------------------------
# Month helpers
# -----------------------------
def month_end(value: date) -> date:
    return value.replace(day=monthrange(value.year, value.month)[1])


def shift_months(value: date, months: int) -> date:
    """Same day `months` months later / earlier - cut off at the month end (31 Mar -> 28 Feb)."""
    return value + relativedelta(months=months)


def is_whole_months(first: date, last: date) -> bool:
    """The range starts on the 1st and ends on a month end."""
    return first.day == 1 and last == month_end(last)


def count_whole_months(first: date, last: date) -> int:
    """Calendar months the range touches (1 - 30 Apr = 1, 15 Apr - 10 May = 2)."""
    return (last.year - first.year) * 12 + last.month - first.month + 1


def count_months(first: date, last: date) -> Decimal:
    """
    Length of the range in months - part months count by their days
    (1 Apr - 15 May = 1.48), so averages per month are fair for "to date"
    periods.
    """
    total = Decimal("0")
    cursor = first
    while cursor <= last:
        end = min(month_end(cursor), last)
        days_in_month = monthrange(cursor.year, cursor.month)[1]
        total += Decimal((end - cursor).days + 1) / Decimal(days_in_month)
        cursor = end + ONE_DAY
    return total


def elapsed_range(first: date, last: date, today: date) -> tuple[date, date]:
    """The part of the range up to today (the whole range when it has not started yet)."""
    if first <= today < last:
        return first, today
    return first, last


# -----------------------------
# Financial year / quarters
# -----------------------------
def financial_year_start(value: date, start_month: int) -> date:
    """First day of the financial year `value` falls in."""
    year = value.year if value.month >= start_month else value.year - 1
    return date(year, start_month, 1)


def quarter_start(value: date, start_month: int) -> date:
    """First day of the (financial year) quarter `value` falls in."""
    fy_start = financial_year_start(value, start_month)
    months = (value.year - fy_start.year) * 12 + value.month - fy_start.month
    return shift_months(fy_start, (months // 3) * 3)


# -----------------------------
# Periods
# -----------------------------
def resolve_period(
    period: str,
    today: date,
    start_month: int,
    from_date: date | None = None,
    to_date: date | None = None,
) -> tuple[date, date]:
    """
    (first day, last day) of a report period. from_date / to_date are
    only used by CUSTOM. Raises ValueError for an unknown period or an
    invalid custom range.
    """
    if period not in ReportPeriod.ALL:
        raise ValueError(f"period must be one of {ReportPeriod.ALL}")

    this_month = today.replace(day=1)

    if period == ReportPeriod.THIS_MONTH:
        return this_month, today

    if period == ReportPeriod.LAST_MONTH:
        return shift_months(this_month, -1), this_month - ONE_DAY

    if period == ReportPeriod.THIS_QUARTER:
        return quarter_start(today, start_month), today

    if period == ReportPeriod.LAST_QUARTER:
        current = quarter_start(today, start_month)
        return shift_months(current, -3), current - ONE_DAY

    if period in LAST_MONTHS:
        return shift_months(this_month, -(LAST_MONTHS[period] - 1)), today

    if period == ReportPeriod.FY_TO_DATE:
        return financial_year_start(today, start_month), today

    if period == ReportPeriod.PREVIOUS_FY:
        current = financial_year_start(today, start_month)
        return shift_months(current, -12), current - ONE_DAY

    if period == ReportPeriod.YEAR_TO_DATE:
        return date(today.year, 1, 1), today

    if period == ReportPeriod.PREVIOUS_YEAR:
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)

    # CUSTOM
    if from_date is None or to_date is None:
        raise ValueError("from_date and to_date are required for a custom period")
    if from_date > to_date:
        raise ValueError("from_date must be before or equal to to_date")
    return from_date, to_date


def shift_range(first: date, last: date, months: int) -> tuple[date, date]:
    """The range moved by `months` months. Whole months stay whole months."""
    shifted_first = shift_months(first, months)
    shifted_last = shift_months(last, months)
    if is_whole_months(first, last):
        shifted_last = month_end(shifted_last)
    return shifted_first, shifted_last


def previous_range(period: str, first: date, last: date) -> tuple[date, date]:
    """
    The period before the range. Presets move back by their length in
    months (ReportPeriod.PREVIOUS_PERIOD_MONTHS). A custom range of whole
    months moves back by its months, any other range by its days.
    """
    months = ReportPeriod.PREVIOUS_PERIOD_MONTHS.get(period)
    if months:
        return shift_range(first, last, -months)

    if is_whole_months(first, last):
        return shift_range(first, last, -count_whole_months(first, last))

    days = (last - first).days + 1
    return first - timedelta(days=days), first - ONE_DAY


def comparison_range(
    period: str,
    compare: str,
    first: date,
    last: date,
) -> tuple[date, date] | None:
    """Range the report is compared with - None when not compared."""
    if compare not in CompareMode.ALL:
        raise ValueError(f"compare must be one of {CompareMode.ALL}")

    if compare == CompareMode.NONE:
        return None
    if compare == CompareMode.SAME_PERIOD_LAST_YEAR:
        return shift_range(first, last, -12)
    return previous_range(period, first, last)


def describe_range(first: date, last: date) -> str:
    """"Apr 2025", "Apr 2025 - Mar 2026", "01 Apr 2025 - 15 Nov 2025" (see period_label)."""
    return period_label(first, last)


# -----------------------------
# Trend buckets
# -----------------------------
def resolve_granularity(granularity: str, first: date, last: date) -> str:
    """AUTO -> DAY / WEEK / MONTH / QUARTER from the length of the range."""
    if granularity not in Granularity.ALL:
        raise ValueError(f"granularity must be one of {Granularity.ALL}")

    if granularity != Granularity.AUTO:
        return granularity

    days = (last - first).days + 1
    if days <= AUTO_DAY_MAX_DAYS:
        return Granularity.DAY
    if days <= AUTO_WEEK_MAX_DAYS:
        return Granularity.WEEK
    if count_whole_months(first, last) <= AUTO_MONTH_MAX_MONTHS:
        return Granularity.MONTH
    return Granularity.QUARTER


def bucket_start(value: date, granularity: str, start_month: int) -> date:
    """First day of the bucket `value` falls in (not cut off at the range)."""
    if granularity == Granularity.DAY:
        return value
    if granularity == Granularity.WEEK:
        return value - timedelta(days=value.weekday())
    if granularity == Granularity.MONTH:
        return value.replace(day=1)
    return quarter_start(value, start_month)


def next_bucket_start(start: date, granularity: str) -> date:
    if granularity == Granularity.DAY:
        return start + ONE_DAY
    if granularity == Granularity.WEEK:
        return start + timedelta(days=7)
    return shift_months(start, BUCKET_MONTHS[granularity])


def bucket_label(
    start: date,
    first: date,
    last: date,
    granularity: str,
    with_year: bool,
) -> str:
    """
    start: first day of the whole bucket. first / last: the bucket cut
    off at the range. Days and weeks show the year only when the range
    spans more than one year.
    """
    day_format = "%d %b %Y" if with_year else "%d %b"

    if granularity == Granularity.DAY:
        return first.strftime(day_format)

    if granularity == Granularity.WEEK:
        # a week cut off to one day at the start / end of the range
        if first == last:
            return first.strftime(day_format)
        return f"{first.strftime(day_format)} - {last.strftime(day_format)}"

    if granularity == Granularity.MONTH:
        return start.strftime("%b %Y")

    end = shift_months(start, 3) - ONE_DAY
    if start.year == end.year:
        return f"{start.strftime('%b')} - {end.strftime('%b %Y')}"
    return f"{start.strftime('%b %Y')} - {end.strftime('%b %Y')}"


def build_buckets(
    first: date,
    last: date,
    granularity: str,
    start_month: int,
) -> list[dict]:
    """
    Buckets covering first -> last, oldest first:
    {key, label, start_date, end_date} - start / end cut off at the range.
    Raises ValueError when there would be more than MAX_TREND_BUCKETS.
    """
    with_year = first.year != last.year
    buckets = []
    start = bucket_start(first, granularity, start_month)

    while start <= last:
        following = next_bucket_start(start, granularity)
        bucket_first = max(start, first)
        bucket_last = min(following - ONE_DAY, last)

        if len(buckets) >= MAX_TREND_BUCKETS:
            raise ValueError(
                f"The range has more than {MAX_TREND_BUCKETS} {granularity.lower()}s - "
                "group by a longer period."
            )

        buckets.append({
            "key": start.isoformat() if granularity in (Granularity.DAY, Granularity.WEEK) else start.strftime("%Y-%m"),
            "label": bucket_label(start, bucket_first, bucket_last, granularity, with_year),
            "start_date": bucket_first,
            "end_date": bucket_last,
        })
        start = following

    return buckets


def bucket_finder(buckets: list[dict]):
    """Returns a function: date -> index of the bucket containing it (None outside)."""
    starts = [bucket["start_date"] for bucket in buckets]
    last = buckets[-1]["end_date"] if buckets else None

    def find(value: date):
        if not buckets or value < starts[0] or value > last:
            return None
        return bisect_right(starts, value) - 1

    return find
