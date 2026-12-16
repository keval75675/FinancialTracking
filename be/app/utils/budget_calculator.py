"""
Pure budget vs actual maths (no database access).

Actuals come in as the NET transaction amount per (category, sub category)
for the period - same sign convention as transactions:
negative = money out, positive = money in.

- Budget item spent = money out minus refunds of its category / sub
  category, never below zero.
- Categories that are not part of the budget (and are included in reports)
  are split into unbudgeted spending (net money out) and income (net
  money in).
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from app.constants.budget import BudgetItemStatus

ZERO = Decimal("0")
HUNDRED = Decimal("100")


def money(value) -> Decimal:
    """Rounds to 2 decimals (half up). str() keeps floats exact."""
    return Decimal(str(value)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def calculate_percentage(part, whole) -> Decimal:
    if not whole:
        return money(0)
    return money(Decimal(part) * HUNDRED / Decimal(whole))


def calculate_status(planned, spent, alert_percentage: int) -> str:
    planned = Decimal(planned)
    spent = Decimal(spent)

    if spent > planned:
        return BudgetItemStatus.EXCEEDED
    if planned > 0 and spent * HUNDRED >= planned * alert_percentage:
        return BudgetItemStatus.WARNING
    return BudgetItemStatus.ON_TRACK


def calculate_period_progress(first: date, last: date, today: date) -> dict:
    total_days = (last - first).days + 1

    if today < first:
        days_elapsed = 0
    elif today > last:
        days_elapsed = total_days
    else:
        days_elapsed = (today - first).days + 1

    return {
        "total_days": total_days,
        "days_elapsed": days_elapsed,
        "days_remaining": total_days - days_elapsed,
        "is_current": first <= today <= last,
    }


def calculate_projection(spent, days_elapsed: int, total_days: int) -> Optional[Decimal]:
    """Spending at the current pace by the end of the period."""
    if days_elapsed <= 0:
        return None
    return money(Decimal(spent) * total_days / days_elapsed)


def item_net_amount(category_id, subcategory_id, actuals: dict) -> Decimal:
    """
    Net amount of the transactions an item covers.
    actuals: {(category_id, subcategory_id): net amount}
    """
    if subcategory_id is None:
        return sum(
            (amount for (cat, _), amount in actuals.items() if cat == category_id),
            ZERO,
        )
    return actuals.get((category_id, subcategory_id), ZERO)


def is_covered(category_id, subcategory_id, item_keys: set) -> bool:
    return (
        (category_id, None) in item_keys
        or (subcategory_id is not None and (category_id, subcategory_id) in item_keys)
    )


def calculate_budget(
    items: list,
    actuals: dict,
    reportable_keys: set,
    alert_percentage: int,
    expected_income=None,
    days_elapsed: int = 0,
    total_days: int = 1,
) -> dict:
    """
    Budget vs actual of one period.

    items:            objects / dicts with category_id, subcategory_id, amount
    actuals:          {(category_id, subcategory_id): net amount}
    reportable_keys:  keys of `actuals` whose category is included in
                      reports - only these count as unbudgeted / income
    """
    def value(item, key):
        return item[key] if isinstance(item, dict) else getattr(item, key)

    rows = []
    item_keys = set()
    total_planned = ZERO
    total_spent = ZERO
    counts = {status: 0 for status in BudgetItemStatus.ALL}

    for item in items:
        category_id = value(item, "category_id")
        subcategory_id = value(item, "subcategory_id")
        planned = money(value(item, "amount"))
        item_keys.add((category_id, subcategory_id))

        net = item_net_amount(category_id, subcategory_id, actuals)
        spent = money(max(-net, ZERO))
        status = calculate_status(planned, spent, alert_percentage)
        counts[status] += 1

        total_planned += planned
        total_spent += spent

        rows.append({
            "planned_amount": planned,
            "spent_amount": spent,
            "remaining_amount": money(planned - spent),
            "percentage_used": calculate_percentage(spent, planned),
            "projected_spent": calculate_projection(spent, days_elapsed, total_days),
            "status": status,
        })

    unbudgeted_spent = ZERO
    actual_income = ZERO
    for (category_id, subcategory_id), net in actuals.items():
        if (category_id, subcategory_id) not in reportable_keys:
            continue
        if is_covered(category_id, subcategory_id, item_keys):
            continue
        if net < 0:
            unbudgeted_spent += -net
        else:
            actual_income += net

    unbudgeted_spent = money(unbudgeted_spent)
    actual_income = money(actual_income)
    total_planned = money(total_planned)
    total_spent = money(total_spent)

    planned_savings = None
    if expected_income is not None:
        expected_income = money(expected_income)
        planned_savings = money(expected_income - total_planned)

    return {
        "items": rows,
        "total_planned": total_planned,
        "total_spent": total_spent,
        "total_remaining": money(total_planned - total_spent),
        "percentage_used": calculate_percentage(total_spent, total_planned),
        "status": calculate_status(total_planned, total_spent, alert_percentage),
        "unbudgeted_spent": unbudgeted_spent,
        "actual_income": actual_income,
        "expected_income": expected_income,
        "planned_savings": planned_savings,
        "actual_savings": money(actual_income - total_spent - unbudgeted_spent),
        "on_track_count": counts[BudgetItemStatus.ON_TRACK],
        "warning_count": counts[BudgetItemStatus.WARNING],
        "exceeded_count": counts[BudgetItemStatus.EXCEEDED],
    }
