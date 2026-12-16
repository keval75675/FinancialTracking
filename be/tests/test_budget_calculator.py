from datetime import date
from decimal import Decimal

import pytest

from app.utils.budget_calculator import (
    calculate_budget,
    calculate_percentage,
    calculate_period_progress,
    calculate_projection,
    calculate_status,
    is_covered,
    item_net_amount,
    money,
)

FOOD, HOUSEHOLD, SALARY, TRANSFER = 1, 2, 3, 4
GROCERIES, DINING, CLEANING = 1, 2, 3


def item(category_id, amount, subcategory_id=None):
    return {"category_id": category_id, "subcategory_id": subcategory_id, "amount": Decimal(amount)}


# -----------------------------
# Small helpers
# -----------------------------
def test_money_rounds_half_up_and_handles_floats():
    assert money(0.1 + 0.2) == Decimal("0.30")
    assert money("2.345") == Decimal("2.35")
    assert money(-2.345) == Decimal("-2.35")


def test_percentage():
    assert calculate_percentage(Decimal("250"), Decimal("1000")) == Decimal("25.00")
    assert calculate_percentage(Decimal("1"), Decimal("3")) == Decimal("33.33")
    assert calculate_percentage(Decimal("1500"), Decimal("1000")) == Decimal("150.00")
    # never divides by zero
    assert calculate_percentage(Decimal("5"), Decimal("0")) == Decimal("0.00")


@pytest.mark.parametrize(
    "spent, expected",
    [
        ("0", "ON_TRACK"),
        ("799.99", "ON_TRACK"),
        ("800", "WARNING"),  # alert % reached
        ("1000", "WARNING"),  # fully used, not over
        ("1000.01", "EXCEEDED"),
    ],
)
def test_status_thresholds(spent, expected):
    assert calculate_status(Decimal("1000"), Decimal(spent), 80) == expected


def test_status_with_100_percent_alert_only_flags_overspending():
    assert calculate_status(Decimal("1000"), Decimal("999"), 100) == "ON_TRACK"
    assert calculate_status(Decimal("1000"), Decimal("1000"), 100) == "WARNING"
    assert calculate_status(Decimal("1000"), Decimal("1001"), 100) == "EXCEEDED"


def test_period_progress_past_current_future():
    first, last = date(2025, 4, 1), date(2025, 4, 30)

    assert calculate_period_progress(first, last, date(2025, 4, 10)) == {
        "total_days": 30,
        "days_elapsed": 10,
        "days_remaining": 20,
        "is_current": True,
    }
    past = calculate_period_progress(first, last, date(2025, 6, 1))
    assert (past["days_elapsed"], past["days_remaining"], past["is_current"]) == (30, 0, False)

    future = calculate_period_progress(first, last, date(2025, 3, 31))
    assert (future["days_elapsed"], future["days_remaining"], future["is_current"]) == (0, 30, False)


def test_projection():
    # 3,000 spent in 10 of 30 days -> 9,000 at this pace
    assert calculate_projection(Decimal("3000"), 10, 30) == Decimal("9000.00")
    # finished period -> the actual spent
    assert calculate_projection(Decimal("3000"), 30, 30) == Decimal("3000.00")
    # not started
    assert calculate_projection(Decimal("0"), 0, 30) is None


def test_item_net_amount_whole_category_sums_every_sub_category():
    actuals = {
        (FOOD, GROCERIES): Decimal("-100"),
        (FOOD, DINING): Decimal("-50"),
        (FOOD, None): Decimal("-5"),
        (HOUSEHOLD, CLEANING): Decimal("-999"),
    }
    assert item_net_amount(FOOD, None, actuals) == Decimal("-155")
    assert item_net_amount(FOOD, DINING, actuals) == Decimal("-50")
    assert item_net_amount(FOOD, 99, actuals) == Decimal("0")


def test_is_covered():
    keys = {(FOOD, None), (HOUSEHOLD, CLEANING)}
    assert is_covered(FOOD, GROCERIES, keys)
    assert is_covered(FOOD, None, keys)
    assert is_covered(HOUSEHOLD, CLEANING, keys)
    assert not is_covered(HOUSEHOLD, None, keys)
    assert not is_covered(HOUSEHOLD, 99, keys)


# -----------------------------
# calculate_budget
# -----------------------------
def test_budget_vs_actual_end_to_end():
    items = [
        item(FOOD, "12000", GROCERIES),
        item(FOOD, "3000", DINING),
        item(HOUSEHOLD, "5000"),
    ]
    actuals = {
        (FOOD, GROCERIES): Decimal("-9600"),  # 80% -> WARNING
        (FOOD, DINING): Decimal("-3500"),  # over -> EXCEEDED
        (HOUSEHOLD, CLEANING): Decimal("-1000"),  # part of whole Household
        (HOUSEHOLD, None): Decimal("-500"),  # also Household
        (FOOD, None): Decimal("-700"),  # Food without sub category: NOT budgeted
        (SALARY, None): Decimal("80000"),  # income
        (TRANSFER, None): Decimal("-20000"),  # excluded from reports
    }
    reportable = set(actuals) - {(TRANSFER, None)}

    result = calculate_budget(items, actuals, reportable, 80, Decimal("90000"), 30, 30)

    groceries, dining, household = result["items"]
    assert groceries == {
        "planned_amount": Decimal("12000.00"),
        "spent_amount": Decimal("9600.00"),
        "remaining_amount": Decimal("2400.00"),
        "percentage_used": Decimal("80.00"),
        "projected_spent": Decimal("9600.00"),
        "status": "WARNING",
    }
    assert dining["status"] == "EXCEEDED"
    assert dining["remaining_amount"] == Decimal("-500.00")
    assert household["spent_amount"] == Decimal("1500.00")
    assert household["status"] == "ON_TRACK"

    assert result["total_planned"] == Decimal("20000.00")
    assert result["total_spent"] == Decimal("14600.00")
    assert result["total_remaining"] == Decimal("5400.00")
    assert result["percentage_used"] == Decimal("73.00")
    assert result["status"] == "ON_TRACK"
    # Food without sub category; Transfer is excluded from reports
    assert result["unbudgeted_spent"] == Decimal("700.00")
    assert result["actual_income"] == Decimal("80000.00")
    assert result["expected_income"] == Decimal("90000.00")
    assert result["planned_savings"] == Decimal("70000.00")
    assert result["actual_savings"] == Decimal("64700.00")  # 80000 - 14600 - 700
    assert (result["on_track_count"], result["warning_count"], result["exceeded_count"]) == (1, 1, 1)


def test_refunds_reduce_spent_but_never_below_zero():
    items = [item(FOOD, "1000"), item(HOUSEHOLD, "1000")]
    actuals = {
        (FOOD, None): Decimal("-800"),
        (FOOD, GROCERIES): Decimal("300"),  # refund
        (HOUSEHOLD, None): Decimal("250"),  # only a refund this period
    }
    result = calculate_budget(items, actuals, set(actuals), 80)

    food, household = result["items"]
    assert food["spent_amount"] == Decimal("500.00")
    assert household["spent_amount"] == Decimal("0.00")
    assert household["remaining_amount"] == Decimal("1000.00")
    # refunds of budgeted categories are not income
    assert result["actual_income"] == Decimal("0.00")


def test_no_transactions():
    result = calculate_budget([item(FOOD, "1000")], {}, set(), 80)

    assert result["total_spent"] == Decimal("0.00")
    assert result["percentage_used"] == Decimal("0.00")
    assert result["status"] == "ON_TRACK"
    assert result["items"][0]["projected_spent"] is None  # period not started
    assert result["unbudgeted_spent"] == Decimal("0.00")
    assert result["actual_income"] == Decimal("0.00")
    assert result["expected_income"] is None
    assert result["planned_savings"] is None


def test_budget_items_count_even_when_category_is_excluded_from_reports():
    # the user explicitly budgeted Transfer - it is tracked
    actuals = {(TRANSFER, None): Decimal("-2000")}
    result = calculate_budget([item(TRANSFER, "5000")], actuals, set(), 80)
    assert result["total_spent"] == Decimal("2000.00")


def test_accepts_model_like_objects():
    class Line:
        category_id = FOOD
        subcategory_id = None
        amount = Decimal("100")

    result = calculate_budget([Line()], {(FOOD, None): Decimal("-40")}, set(), 80)
    assert result["total_spent"] == Decimal("40.00")
