import random
from datetime import date, timedelta

import pytest

from app.utils.recurring_schedule import (
    clamp_day,
    first_occurrence,
    get_next_occurrence,
    get_occurrences,
    occurrence_at,
)


def dates(*values):
    return [date.fromisoformat(v) for v in values]


# -----------------------------
# Helpers
# -----------------------------
def test_clamp_day_moves_to_month_end():
    assert clamp_day(2025, 2, 31) == date(2025, 2, 28)
    assert clamp_day(2024, 2, 31) == date(2024, 2, 29)
    assert clamp_day(2025, 4, 31) == date(2025, 4, 30)
    assert clamp_day(2025, 1, 15) == date(2025, 1, 15)


# -----------------------------
# Daily
# -----------------------------
def test_daily():
    assert get_occurrences(date(2025, 1, 30), "DAILY", limit=4) == dates(
        "2025-01-30", "2025-01-31", "2025-02-01", "2025-02-02"
    )


def test_daily_every_three_days():
    assert get_occurrences(date(2025, 1, 1), "DAILY", interval_count=3, limit=3) == dates(
        "2025-01-01", "2025-01-04", "2025-01-07"
    )


# -----------------------------
# Weekly
# -----------------------------
def test_weekly_defaults_to_start_weekday():
    # 2025-01-01 is a Wednesday
    assert get_occurrences(date(2025, 1, 1), "WEEKLY", limit=3) == dates(
        "2025-01-01", "2025-01-08", "2025-01-15"
    )


def test_weekly_on_later_weekday_of_start_week():
    # Friday of the start week
    assert get_occurrences(date(2025, 1, 1), "WEEKLY", day_of_week=4, limit=2) == dates(
        "2025-01-03", "2025-01-10"
    )


def test_weekly_weekday_already_passed_in_start_week():
    # Monday 30 Dec is before the start -> next Monday
    assert get_occurrences(date(2025, 1, 1), "WEEKLY", day_of_week=0, limit=2) == dates(
        "2025-01-06", "2025-01-13"
    )


def test_fortnightly_keeps_the_start_week_rhythm():
    # every 2 weeks on Monday; Monday of the start week has passed,
    # so the first one is 2 weeks after it
    assert get_occurrences(
        date(2025, 1, 1), "WEEKLY", interval_count=2, day_of_week=0, limit=3
    ) == dates("2025-01-13", "2025-01-27", "2025-02-10")


# -----------------------------
# Month based
# -----------------------------
def test_monthly_defaults_to_start_day():
    assert get_occurrences(date(2025, 1, 10), "MONTHLY", limit=3) == dates(
        "2025-01-10", "2025-02-10", "2025-03-10"
    )


def test_monthly_day_already_passed_starts_next_month():
    assert get_occurrences(date(2025, 1, 10), "MONTHLY", day_of_month=5, limit=2) == dates(
        "2025-02-05", "2025-03-05"
    )


def test_monthly_month_end_does_not_drift():
    # 31 -> 28 Feb -> back to 31 Mar (not 28 Mar)
    assert get_occurrences(date(2025, 1, 1), "MONTHLY", day_of_month=31, limit=5) == dates(
        "2025-01-31", "2025-02-28", "2025-03-31", "2025-04-30", "2025-05-31"
    )


def test_monthly_from_start_on_31st_without_day_of_month():
    assert get_occurrences(date(2024, 1, 31), "MONTHLY", limit=3) == dates(
        "2024-01-31", "2024-02-29", "2024-03-31"
    )


def test_every_two_months():
    assert get_occurrences(date(2025, 1, 15), "MONTHLY", interval_count=2, limit=3) == dates(
        "2025-01-15", "2025-03-15", "2025-05-15"
    )


def test_quarterly():
    assert get_occurrences(date(2025, 1, 15), "QUARTERLY", limit=4) == dates(
        "2025-01-15", "2025-04-15", "2025-07-15", "2025-10-15"
    )


def test_quarterly_day_passed_keeps_start_month_cycle():
    # premium due on the 15th, set up on 20 Jan -> next due 15 Apr
    assert get_occurrences(date(2025, 1, 20), "QUARTERLY", day_of_month=15, limit=2) == dates(
        "2025-04-15", "2025-07-15"
    )


def test_half_yearly():
    assert get_occurrences(date(2025, 3, 1), "HALF_YEARLY", limit=3) == dates(
        "2025-03-01", "2025-09-01", "2026-03-01"
    )


def test_yearly_leap_day():
    assert get_occurrences(date(2024, 2, 29), "YEARLY", limit=5) == dates(
        "2024-02-29", "2025-02-28", "2026-02-28", "2027-02-28", "2028-02-29"
    )


def test_yearly_day_passed_moves_to_next_year():
    assert get_occurrences(date(2025, 3, 20), "YEARLY", day_of_month=15, limit=2) == dates(
        "2026-03-15", "2027-03-15"
    )


# -----------------------------
# Bounds
# -----------------------------
def test_end_date_is_inclusive():
    assert get_occurrences(
        date(2025, 1, 5), "MONTHLY", end_date=date(2025, 3, 5), limit=10
    ) == dates("2025-01-05", "2025-02-05", "2025-03-05")


def test_no_occurrence_before_end_date():
    assert get_occurrences(
        date(2025, 1, 10), "MONTHLY", day_of_month=5, end_date=date(2025, 1, 31), limit=10
    ) == []
    assert get_next_occurrence(
        date(2025, 1, 10), "MONTHLY", day_of_month=5, end_date=date(2025, 1, 31)
    ) is None


def test_after_is_exclusive():
    assert get_next_occurrence(
        date(2025, 1, 5), "MONTHLY", after=date(2025, 2, 5)
    ) == date(2025, 3, 5)
    assert get_next_occurrence(
        date(2025, 1, 5), "MONTHLY", after=date(2025, 2, 4)
    ) == date(2025, 2, 5)


def test_after_before_start_returns_first_occurrence():
    assert get_next_occurrence(
        date(2025, 1, 5), "WEEKLY", after=date(2020, 1, 1)
    ) == date(2025, 1, 5)


def test_after_far_in_the_future_jumps_directly():
    # 30 years of daily occurrences - must not scan
    assert get_next_occurrence(
        date(2000, 1, 1), "DAILY", after=date(2030, 6, 15)
    ) == date(2030, 6, 16)
    assert get_next_occurrence(
        date(2000, 1, 31), "MONTHLY", after=date(2030, 2, 28)
    ) == date(2030, 3, 31)


def test_occurrence_at_index():
    assert occurrence_at(0, date(2025, 1, 31), "MONTHLY") == date(2025, 1, 31)
    assert occurrence_at(1, date(2025, 1, 31), "MONTHLY") == date(2025, 2, 28)
    assert occurrence_at(13, date(2025, 1, 31), "MONTHLY") == date(2026, 2, 28)


# -----------------------------
# Cross check with a brute force, day by day reference
# -----------------------------
MONTHS = {"MONTHLY": 1, "QUARTERLY": 3, "HALF_YEARLY": 6, "YEARLY": 12}


def reference_occurrences(start, frequency, interval, dom, dow, horizon):
    """Independent implementation of the documented rule:
    the chosen day in the period of start_date and every N-th period
    after it, skipping dates before start_date."""
    result = []
    day = start
    while day <= horizon:
        if frequency == "DAILY":
            match = (day - start).days % interval == 0
        elif frequency == "WEEKLY":
            weekday = start.weekday() if dow is None else dow
            start_monday = start - timedelta(days=start.weekday())
            weeks = (day - start_monday).days // 7
            match = day.weekday() == weekday and weeks % interval == 0
        else:
            months = (day.year - start.year) * 12 + day.month - start.month
            wanted = clamp_day(day.year, day.month, dom or start.day)
            match = day == wanted and months % (MONTHS[frequency] * interval) == 0
        if match:
            result.append(day)
        day += timedelta(days=1)
    return result


@pytest.mark.parametrize("seed", range(60))
def test_matches_brute_force_reference(seed):
    rnd = random.Random(seed)
    frequency = rnd.choice(["DAILY", "WEEKLY", "MONTHLY", "QUARTERLY", "HALF_YEARLY", "YEARLY"])
    start = date(2023, 1, 1) + timedelta(days=rnd.randint(0, 800))
    interval = rnd.choice([1, 1, 2, 3])
    dom = rnd.choice([None, 1, 15, 28, 29, 30, 31]) if frequency in MONTHS else None
    dow = rnd.choice([None, 0, 3, 6]) if frequency == "WEEKLY" else None
    horizon = start + timedelta(days=2000)

    expected = reference_occurrences(start, frequency, interval, dom, dow, horizon)
    actual = get_occurrences(
        start, frequency, interval, dom, dow, end_date=horizon, limit=10_000
    )
    assert actual == expected

    assert first_occurrence(start, frequency, interval, dom, dow) == expected[0]

    # "next after X" must agree with the full list for arbitrary X
    for _ in range(25):
        after = start + timedelta(days=rnd.randint(-30, 1900))
        want = next((d for d in expected if d > after), None)
        assert get_next_occurrence(
            start, frequency, interval, dom, dow, end_date=horizon, after=after
        ) == want
