from datetime import date
from decimal import Decimal

from app.utils.fd_calculator import (
    calculate_current_value,
    calculate_maturity,
    calculate_maturity_date,
    calculate_progress,
    tenure_in_years,
)


# -----------------------------
# Maturity date
# -----------------------------
def test_maturity_date_adds_months():
    assert calculate_maturity_date(date(2025, 1, 15), 12, 0) == date(2026, 1, 15)


def test_maturity_date_adds_months_and_days():
    assert calculate_maturity_date(date(2025, 1, 1), 12, 15) == date(2026, 1, 16)


def test_maturity_date_days_only():
    assert calculate_maturity_date(date(2025, 1, 1), 0, 444) == date(2026, 3, 21)


def test_maturity_date_clamps_end_of_month():
    # 31 Jan + 1 month -> 28 Feb (non leap year)
    assert calculate_maturity_date(date(2025, 1, 31), 1, 0) == date(2025, 2, 28)


# -----------------------------
# Tenure
# -----------------------------
def test_tenure_in_years():
    assert tenure_in_years(12, 0) == Decimal(1)
    assert tenure_in_years(18, 0) == Decimal("1.5")
    assert tenure_in_years(0, 365) == Decimal(1)


# -----------------------------
# Maturity amount
# -----------------------------
def test_quarterly_compounding_one_year():
    result = calculate_maturity(
        Decimal("100000"), Decimal("7.5"), 12, 0, "QUARTERLY", "CUMULATIVE"
    )
    assert result["maturity_amount"] == Decimal("107713.59")
    assert result["total_interest"] == Decimal("7713.59")
    assert result["periodic_payout"] == Decimal("0.00")


def test_monthly_compounding_one_year():
    result = calculate_maturity(
        Decimal("100000"), Decimal("7.5"), 12, 0, "MONTHLY", "CUMULATIVE"
    )
    assert result["maturity_amount"] == Decimal("107763.26")


def test_yearly_compounding_two_years():
    result = calculate_maturity(
        Decimal("100000"), Decimal("7"), 24, 0, "YEARLY", "CUMULATIVE"
    )
    assert result["maturity_amount"] == Decimal("114490.00")


def test_simple_interest():
    result = calculate_maturity(
        Decimal("100000"), Decimal("7.5"), 12, 0, "SIMPLE", "CUMULATIVE"
    )
    assert result["maturity_amount"] == Decimal("107500.00")
    assert result["total_interest"] == Decimal("7500.00")


def test_quarterly_payout_returns_principal_on_maturity():
    result = calculate_maturity(
        Decimal("200000"), Decimal("8"), 12, 0, "QUARTERLY", "QUARTERLY"
    )
    assert result["maturity_amount"] == Decimal("200000.00")
    assert result["total_interest"] == Decimal("16000.00")
    assert result["periodic_payout"] == Decimal("4000.00")


def test_monthly_payout_periodic_amount():
    result = calculate_maturity(
        Decimal("120000"), Decimal("7"), 24, 0, "QUARTERLY", "MONTHLY"
    )
    assert result["periodic_payout"] == Decimal("700.00")
    assert result["total_interest"] == Decimal("16800.00")


def test_tenure_with_days_uses_365_day_year():
    result = calculate_maturity(
        Decimal("100000"), Decimal("7.3"), 0, 365, "SIMPLE", "CUMULATIVE"
    )
    assert result["maturity_amount"] == Decimal("107300.00")


# -----------------------------
# Current value / progress
# -----------------------------
def test_current_value_before_start_is_principal():
    value = calculate_current_value(
        Decimal("100000"), Decimal("7.5"),
        date(2025, 1, 1), date(2026, 1, 1),
        "QUARTERLY", "CUMULATIVE",
        as_of=date(2024, 12, 1),
    )
    assert value == Decimal("100000.00")


def test_current_value_after_maturity_is_maturity_amount():
    value = calculate_current_value(
        Decimal("100000"), Decimal("7.5"),
        date(2025, 1, 1), date(2026, 1, 1),
        "QUARTERLY", "CUMULATIVE",
        as_of=date(2026, 6, 1),
        maturity_amount=Decimal("107713.59"),
    )
    assert value == Decimal("107713.59")


def test_current_value_midway_accrues_interest():
    value = calculate_current_value(
        Decimal("100000"), Decimal("7.5"),
        date(2025, 1, 1), date(2026, 1, 1),
        "SIMPLE", "CUMULATIVE",
        as_of=date(2025, 7, 2),  # 182 days
    )
    # 100000 * 7.5% * 182/365
    assert value == Decimal("103739.73")


def test_current_value_for_payout_fd_stays_at_principal():
    value = calculate_current_value(
        Decimal("100000"), Decimal("7.5"),
        date(2025, 1, 1), date(2026, 1, 1),
        "QUARTERLY", "MONTHLY",
        as_of=date(2025, 7, 1),
    )
    assert value == Decimal("100000.00")


def test_progress_midway():
    progress = calculate_progress(
        date(2025, 1, 1), date(2025, 12, 31), as_of=date(2025, 7, 2)
    )
    assert progress["total_days"] == 364
    assert progress["days_elapsed"] == 182
    assert progress["days_remaining"] == 182
    assert progress["progress_percentage"] == Decimal("50.00")


def test_progress_after_maturity_is_capped_and_remaining_negative():
    progress = calculate_progress(
        date(2025, 1, 1), date(2025, 12, 31), as_of=date(2026, 1, 10)
    )
    assert progress["progress_percentage"] == Decimal("100.00")
    assert progress["days_remaining"] == -10
