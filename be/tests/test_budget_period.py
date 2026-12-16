from datetime import date, timedelta

import pytest

from app.utils.budget_period import (
    get_period,
    get_period_for_date,
    period_index,
    period_label,
    period_start,
    previous_full_months,
)


def d(value):
    return date.fromisoformat(value)


# -----------------------------
# get_period
# -----------------------------
@pytest.mark.parametrize(
    "period_type, index, expected",
    [
        ("MONTHLY", 0, ("2025-01-01", "2025-01-31")),
        ("MONTHLY", 1, ("2025-02-01", "2025-02-28")),
        ("MONTHLY", 11, ("2025-12-01", "2025-12-31")),
        ("QUARTERLY", 0, ("2025-01-01", "2025-03-31")),
        ("QUARTERLY", 3, ("2025-10-01", "2025-12-31")),
        ("HALF_YEARLY", 1, ("2025-07-01", "2025-12-31")),
        ("YEARLY", 0, ("2025-01-01", "2025-12-31")),
        ("YEARLY", 1, ("2026-01-01", "2026-12-31")),
    ],
)
def test_calendar_aligned_periods(period_type, index, expected):
    first, last = get_period(d("2025-01-01"), period_type, index)
    assert (first.isoformat(), last.isoformat()) == expected


def test_financial_year_budget_starting_1_april():
    assert get_period(d("2025-04-01"), "YEARLY", 0) == (d("2025-04-01"), d("2026-03-31"))
    assert get_period(d("2025-04-01"), "QUARTERLY", 3) == (d("2026-01-01"), d("2026-03-31"))


def test_salary_cycle_periods_run_from_anchor_day_to_day_before():
    # budget starts on salary day, the 25th
    assert get_period(d("2025-01-25"), "MONTHLY", 0) == (d("2025-01-25"), d("2025-02-24"))
    assert get_period(d("2025-01-25"), "MONTHLY", 1) == (d("2025-02-25"), d("2025-03-24"))
    # across the year end
    assert get_period(d("2025-01-25"), "MONTHLY", 11) == (d("2025-12-25"), d("2026-01-24"))


def test_month_end_anchor_does_not_drift():
    start = d("2025-01-31")
    starts = [period_start(start, "MONTHLY", i) for i in range(4)]
    # always calculated from the anchor: 31 Jan -> 28 Feb -> 31 Mar -> 30 Apr
    assert starts == [d("2025-01-31"), d("2025-02-28"), d("2025-03-31"), d("2025-04-30")]


def test_leap_year_february():
    assert get_period(d("2024-01-01"), "MONTHLY", 1) == (d("2024-02-01"), d("2024-02-29"))
    assert get_period(d("2024-02-29"), "YEARLY", 1) == (d("2025-02-28"), d("2026-02-27"))


@pytest.mark.parametrize("start", ["2025-01-01", "2025-01-25", "2025-01-31", "2024-02-29"])
@pytest.mark.parametrize("period_type", ["MONTHLY", "QUARTERLY", "HALF_YEARLY", "YEARLY"])
def test_periods_have_no_gaps_or_overlaps(start, period_type):
    start = d(start)
    previous_last = None
    for index in range(30):
        first, last = get_period(start, period_type, index)
        assert first <= last
        if previous_last is not None:
            assert first == previous_last + timedelta(days=1)
        previous_last = last


def test_last_period_is_cut_off_at_end_date():
    end = d("2025-03-15")
    assert get_period(d("2025-01-01"), "MONTHLY", 2, end) == (d("2025-03-01"), d("2025-03-15"))
    # earlier periods are not affected
    assert get_period(d("2025-01-01"), "MONTHLY", 1, end) == (d("2025-02-01"), d("2025-02-28"))


# -----------------------------
# period_index / get_period_for_date
# -----------------------------
@pytest.mark.parametrize("start", ["2025-01-01", "2025-01-25", "2025-01-31", "2024-02-29"])
@pytest.mark.parametrize("period_type", ["MONTHLY", "QUARTERLY", "YEARLY"])
def test_every_day_maps_to_the_period_that_contains_it(start, period_type):
    start = d(start)
    value = start
    while value < start + timedelta(days=800):
        index = period_index(start, period_type, value)
        first, last = get_period(start, period_type, index)
        assert first <= value <= last, (value, index, first, last)
        value += timedelta(days=1)


def test_period_index_of_salary_cycle():
    start = d("2025-01-25")
    assert period_index(start, "MONTHLY", d("2025-02-24")) == 0
    assert period_index(start, "MONTHLY", d("2025-02-25")) == 1
    assert period_index(start, "MONTHLY", d("2025-03-01")) == 1


def test_period_index_before_start_is_negative():
    assert period_index(d("2025-04-01"), "MONTHLY", d("2025-03-31")) == -1


def test_get_period_for_date_inside_budget():
    assert get_period_for_date(d("2025-01-01"), "QUARTERLY", d("2025-05-20")) == (
        1,
        d("2025-04-01"),
        d("2025-06-30"),
    )


def test_get_period_for_date_outside_budget_is_none():
    start, end = d("2025-01-01"), d("2025-06-30")
    assert get_period_for_date(start, "MONTHLY", d("2024-12-31"), end) is None
    assert get_period_for_date(start, "MONTHLY", d("2025-07-01"), end) is None
    assert get_period_for_date(start, "MONTHLY", d("2025-06-30"), end) == (
        5,
        d("2025-06-01"),
        d("2025-06-30"),
    )


# -----------------------------
# period_label
# -----------------------------
def test_period_labels():
    assert period_label(d("2025-04-01"), d("2025-04-30")) == "Apr 2025"
    assert period_label(d("2025-04-01"), d("2026-03-31")) == "Apr 2025 - Mar 2026"
    assert period_label(d("2025-01-25"), d("2025-02-24")) == "25 Jan 2025 - 24 Feb 2025"
    # cut off by the end date
    assert period_label(d("2025-03-01"), d("2025-03-15")) == "01 Mar 2025 - 15 Mar 2025"


# -----------------------------
# previous_full_months
# -----------------------------
def test_previous_full_months():
    assert previous_full_months(d("2025-05-15"), 3) == (d("2025-02-01"), d("2025-04-30"))
    assert previous_full_months(d("2025-01-01"), 1) == (d("2024-12-01"), d("2024-12-31"))
    assert previous_full_months(d("2025-03-31"), 12) == (d("2024-03-01"), d("2025-02-28"))
