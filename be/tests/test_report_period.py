from datetime import date
from decimal import Decimal

import pytest

from app.constants.financial_overview import MAX_TREND_BUCKETS
from app.utils.report_period import (
    bucket_finder,
    build_buckets,
    comparison_range,
    count_months,
    count_whole_months,
    describe_range,
    elapsed_range,
    financial_year_start,
    is_whole_months,
    previous_range,
    quarter_start,
    resolve_granularity,
    resolve_period,
    shift_range,
)


def d(value):
    return date.fromisoformat(value)


def iso(pair):
    return tuple(x.isoformat() for x in pair) if pair else pair


TODAY = d("2025-11-15")


# -----------------------------
# Financial year / quarters
# -----------------------------
@pytest.mark.parametrize(
    "value, start_month, expected",
    [
        ("2025-11-15", 4, "2025-04-01"),
        ("2025-04-01", 4, "2025-04-01"),
        ("2025-03-31", 4, "2024-04-01"),
        ("2025-01-10", 4, "2024-04-01"),
        # calendar financial year
        ("2025-11-15", 1, "2025-01-01"),
        # July - June financial year
        ("2025-06-30", 7, "2024-07-01"),
        ("2025-07-01", 7, "2025-07-01"),
    ],
)
def test_financial_year_start(value, start_month, expected):
    assert financial_year_start(d(value), start_month) == d(expected)


@pytest.mark.parametrize(
    "value, start_month, expected",
    [
        ("2025-11-15", 4, "2025-10-01"),
        ("2025-04-30", 4, "2025-04-01"),
        ("2025-02-10", 4, "2025-01-01"),
        ("2025-03-31", 4, "2025-01-01"),
        # quarters follow the financial year: Feb-Apr, May-Jul, ...
        ("2025-03-15", 2, "2025-02-01"),
        ("2025-01-20", 2, "2024-11-01"),
    ],
)
def test_quarter_start_follows_the_financial_year(value, start_month, expected):
    assert quarter_start(d(value), start_month) == d(expected)


# -----------------------------
# Periods
# -----------------------------
@pytest.mark.parametrize(
    "period, expected",
    [
        ("THIS_MONTH", ("2025-11-01", "2025-11-15")),
        ("LAST_MONTH", ("2025-10-01", "2025-10-31")),
        ("THIS_QUARTER", ("2025-10-01", "2025-11-15")),
        ("LAST_QUARTER", ("2025-07-01", "2025-09-30")),
        ("LAST_3_MONTHS", ("2025-09-01", "2025-11-15")),
        ("LAST_6_MONTHS", ("2025-06-01", "2025-11-15")),
        ("LAST_12_MONTHS", ("2024-12-01", "2025-11-15")),
        ("FY_TO_DATE", ("2025-04-01", "2025-11-15")),
        ("PREVIOUS_FY", ("2024-04-01", "2025-03-31")),
        ("YEAR_TO_DATE", ("2025-01-01", "2025-11-15")),
        ("PREVIOUS_YEAR", ("2024-01-01", "2024-12-31")),
    ],
)
def test_resolve_preset_periods(period, expected):
    assert iso(resolve_period(period, TODAY, 4)) == expected


def test_financial_year_periods_use_the_start_month():
    assert iso(resolve_period("FY_TO_DATE", TODAY, 1)) == ("2025-01-01", "2025-11-15")
    assert iso(resolve_period("PREVIOUS_FY", TODAY, 7)) == ("2024-07-01", "2025-06-30")


def test_periods_across_the_year_end():
    today = d("2026-01-10")
    assert iso(resolve_period("LAST_MONTH", today, 4)) == ("2025-12-01", "2025-12-31")
    assert iso(resolve_period("LAST_QUARTER", today, 4)) == ("2025-10-01", "2025-12-31")
    assert iso(resolve_period("FY_TO_DATE", today, 4)) == ("2025-04-01", "2026-01-10")
    assert iso(resolve_period("LAST_3_MONTHS", today, 4)) == ("2025-11-01", "2026-01-10")


def test_custom_period_uses_the_dates():
    assert iso(resolve_period("CUSTOM", TODAY, 4, d("2025-02-10"), d("2025-03-05"))) == ("2025-02-10", "2025-03-05")
    # one day
    assert iso(resolve_period("CUSTOM", TODAY, 4, d("2025-02-10"), d("2025-02-10"))) == ("2025-02-10", "2025-02-10")


def test_custom_period_requires_valid_dates():
    with pytest.raises(ValueError, match="required"):
        resolve_period("CUSTOM", TODAY, 4, d("2025-02-10"), None)
    with pytest.raises(ValueError, match="before or equal"):
        resolve_period("CUSTOM", TODAY, 4, d("2025-03-10"), d("2025-02-10"))


def test_unknown_period_is_rejected():
    with pytest.raises(ValueError, match="period must be one of"):
        resolve_period("LAST_WEEK", TODAY, 4)


# -----------------------------
# Moving ranges
# -----------------------------
def test_whole_months():
    assert is_whole_months(d("2025-04-01"), d("2025-04-30"))
    assert is_whole_months(d("2024-02-01"), d("2024-02-29"))
    assert not is_whole_months(d("2025-04-01"), d("2025-04-29"))
    assert not is_whole_months(d("2025-04-02"), d("2025-04-30"))
    assert count_whole_months(d("2025-04-01"), d("2025-04-30")) == 1
    assert count_whole_months(d("2025-04-15"), d("2026-03-10")) == 12


def test_shift_range_keeps_whole_months_whole():
    # 30 Apr -> 31 Mar (not 30 Mar)
    assert iso(shift_range(d("2025-04-01"), d("2025-04-30"), -1)) == ("2025-03-01", "2025-03-31")
    assert iso(shift_range(d("2025-03-01"), d("2025-03-31"), -1)) == ("2025-02-01", "2025-02-28")
    # leap year
    assert iso(shift_range(d("2025-02-01"), d("2025-02-28"), -12)) == ("2024-02-01", "2024-02-29")


def test_shift_range_of_part_months_keeps_the_days():
    assert iso(shift_range(d("2025-11-01"), d("2025-11-15"), -1)) == ("2025-10-01", "2025-10-15")
    # cut off at the month end
    assert iso(shift_range(d("2025-03-10"), d("2025-03-31"), -1)) == ("2025-02-10", "2025-02-28")


@pytest.mark.parametrize(
    "period, expected",
    [
        # "to date" periods are compared like for like
        ("THIS_MONTH", ("2025-10-01", "2025-10-15")),
        ("THIS_QUARTER", ("2025-07-01", "2025-08-15")),
        ("FY_TO_DATE", ("2024-04-01", "2024-11-15")),
        ("YEAR_TO_DATE", ("2024-01-01", "2024-11-15")),
        ("LAST_3_MONTHS", ("2025-06-01", "2025-08-15")),
        ("LAST_6_MONTHS", ("2024-12-01", "2025-05-15")),
        ("LAST_12_MONTHS", ("2023-12-01", "2024-11-15")),
        # whole periods
        ("LAST_MONTH", ("2025-09-01", "2025-09-30")),
        ("LAST_QUARTER", ("2025-04-01", "2025-06-30")),
        ("PREVIOUS_FY", ("2023-04-01", "2024-03-31")),
        ("PREVIOUS_YEAR", ("2023-01-01", "2023-12-31")),
    ],
)
def test_previous_period_of_presets(period, expected):
    first, last = resolve_period(period, TODAY, 4)
    assert iso(previous_range(period, first, last)) == expected


def test_previous_period_of_custom_whole_months_moves_by_months():
    # Feb + Mar -> Dec + Jan
    assert iso(previous_range("CUSTOM", d("2025-02-01"), d("2025-03-31"))) == ("2024-12-01", "2025-01-31")


def test_previous_period_of_custom_days_is_just_before():
    # 10 days -> the 10 days before
    assert iso(previous_range("CUSTOM", d("2025-03-05"), d("2025-03-14"))) == ("2025-02-23", "2025-03-04")
    assert iso(previous_range("CUSTOM", d("2025-03-05"), d("2025-03-05"))) == ("2025-03-04", "2025-03-04")


def test_comparison_range():
    first, last = d("2025-04-01"), d("2025-11-15")
    assert iso(comparison_range("FY_TO_DATE", "PREVIOUS_PERIOD", first, last)) == ("2024-04-01", "2024-11-15")
    assert iso(comparison_range("CUSTOM", "SAME_PERIOD_LAST_YEAR", d("2025-03-05"), d("2025-03-14"))) == (
        "2024-03-05",
        "2024-03-14",
    )
    assert comparison_range("FY_TO_DATE", "NONE", first, last) is None
    with pytest.raises(ValueError, match="compare must be one of"):
        comparison_range("FY_TO_DATE", "LAST_DECADE", first, last)


# -----------------------------
# Months (averages)
# -----------------------------
def test_count_months_counts_part_months_by_days():
    assert count_months(d("2025-04-01"), d("2025-04-30")) == Decimal("1")
    assert count_months(d("2025-04-01"), d("2026-03-31")) == Decimal("12")
    # 7 months + 15 of 30 days
    assert count_months(d("2025-04-01"), d("2025-11-15")) == Decimal("7.5")
    assert count_months(d("2025-02-15"), d("2025-02-28")) == Decimal("14") / Decimal("28")


def test_elapsed_range_stops_today():
    assert iso(elapsed_range(d("2025-11-01"), d("2025-11-30"), TODAY)) == ("2025-11-01", "2025-11-15")
    # past and future ranges are used as they are
    assert iso(elapsed_range(d("2025-01-01"), d("2025-01-31"), TODAY)) == ("2025-01-01", "2025-01-31")
    assert iso(elapsed_range(d("2026-01-01"), d("2026-01-31"), TODAY)) == ("2026-01-01", "2026-01-31")


def test_describe_range():
    assert describe_range(d("2025-04-01"), d("2025-04-30")) == "Apr 2025"
    assert describe_range(d("2025-04-01"), d("2026-03-31")) == "Apr 2025 - Mar 2026"
    assert describe_range(d("2025-04-01"), d("2025-11-15")) == "01 Apr 2025 - 15 Nov 2025"


# -----------------------------
# Granularity / buckets
# -----------------------------
@pytest.mark.parametrize(
    "first, last, expected",
    [
        ("2025-11-01", "2025-11-15", "DAY"),
        ("2025-01-01", "2025-01-31", "DAY"),
        ("2025-01-01", "2025-02-01", "WEEK"),
        ("2025-07-01", "2025-09-30", "WEEK"),
        ("2025-07-01", "2025-10-01", "MONTH"),
        ("2025-04-01", "2026-03-31", "MONTH"),
        ("2023-04-01", "2026-03-31", "MONTH"),
        ("2023-04-01", "2026-04-01", "QUARTER"),
    ],
)
def test_auto_granularity(first, last, expected):
    assert resolve_granularity("AUTO", d(first), d(last)) == expected


def test_explicit_granularity_is_kept():
    assert resolve_granularity("MONTH", d("2025-11-01"), d("2025-11-15")) == "MONTH"
    with pytest.raises(ValueError, match="granularity must be one of"):
        resolve_granularity("HOUR", d("2025-11-01"), d("2025-11-15"))


def test_day_buckets():
    buckets = build_buckets(d("2025-11-01"), d("2025-11-03"), "DAY", 4)
    assert [(b["key"], b["label"]) for b in buckets] == [
        ("2025-11-01", "01 Nov"),
        ("2025-11-02", "02 Nov"),
        ("2025-11-03", "03 Nov"),
    ]
    assert buckets[0]["start_date"] == buckets[0]["end_date"] == d("2025-11-01")


def test_week_buckets_run_monday_to_sunday_and_are_cut_off_at_the_range():
    # 1 Nov 2025 is a Saturday
    buckets = build_buckets(d("2025-11-01"), d("2025-11-15"), "WEEK", 4)
    assert [(b["key"], b["label"]) for b in buckets] == [
        ("2025-10-27", "01 Nov - 02 Nov"),
        ("2025-11-03", "03 Nov - 09 Nov"),
        ("2025-11-10", "10 Nov - 15 Nov"),
    ]
    assert iso((buckets[0]["start_date"], buckets[0]["end_date"])) == ("2025-11-01", "2025-11-02")
    assert iso((buckets[-1]["start_date"], buckets[-1]["end_date"])) == ("2025-11-10", "2025-11-15")


def test_week_cut_off_to_one_day_is_labelled_as_the_day():
    # 2 Nov 2025 is a Sunday
    buckets = build_buckets(d("2025-11-02"), d("2025-11-10"), "WEEK", 4)
    assert [b["label"] for b in buckets] == ["02 Nov", "03 Nov - 09 Nov", "10 Nov"]


def test_month_buckets():
    buckets = build_buckets(d("2025-04-01"), d("2025-11-15"), "MONTH", 4)
    assert len(buckets) == 8
    assert (buckets[0]["key"], buckets[0]["label"]) == ("2025-04", "Apr 2025")
    assert (buckets[-1]["key"], buckets[-1]["label"]) == ("2025-11", "Nov 2025")
    assert iso((buckets[-1]["start_date"], buckets[-1]["end_date"])) == ("2025-11-01", "2025-11-15")


def test_quarter_buckets_follow_the_financial_year():
    buckets = build_buckets(d("2025-02-10"), d("2025-12-31"), "QUARTER", 4)
    assert [(b["key"], b["label"]) for b in buckets] == [
        ("2025-01", "Jan - Mar 2025"),
        ("2025-04", "Apr - Jun 2025"),
        ("2025-07", "Jul - Sep 2025"),
        ("2025-10", "Oct - Dec 2025"),
    ]
    assert buckets[0]["start_date"] == d("2025-02-10")
    # quarter across the year end
    buckets = build_buckets(d("2025-11-01"), d("2026-01-31"), "QUARTER", 2)
    assert buckets[0]["label"] == "Nov 2025 - Jan 2026"


def test_day_and_week_labels_show_the_year_when_the_range_spans_years():
    buckets = build_buckets(d("2025-12-30"), d("2026-01-01"), "DAY", 4)
    assert [b["label"] for b in buckets] == ["30 Dec 2025", "31 Dec 2025", "01 Jan 2026"]


def test_too_many_buckets_are_refused():
    with pytest.raises(ValueError, match="group by a longer period"):
        build_buckets(d("2020-01-01"), d("2025-12-31"), "DAY", 4)
    # just below the limit
    last = date.fromordinal(d("2025-01-01").toordinal() + MAX_TREND_BUCKETS - 1)
    assert len(build_buckets(d("2025-01-01"), last, "DAY", 4)) == MAX_TREND_BUCKETS


def test_bucket_finder():
    buckets = build_buckets(d("2025-04-01"), d("2025-06-30"), "MONTH", 4)
    find = bucket_finder(buckets)
    assert find(d("2025-04-01")) == 0
    assert find(d("2025-05-31")) == 1
    assert find(d("2025-06-30")) == 2
    # outside the range
    assert find(d("2025-03-31")) is None
    assert find(d("2025-07-01")) is None
    assert bucket_finder([])(d("2025-04-01")) is None
