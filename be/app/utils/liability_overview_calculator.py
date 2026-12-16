"""
Pure liability maths for the financial overview (no database access).

Works on liabilities as mapped by LiabilityService.map_liability (terms,
ledger totals, schedule) - everything is "as of today":
- totals of the active liabilities (same as the Liabilities page summary),
  plus the lifetime interest (paid + remaining) and the debt free date
- the balance of every active loan over its life: the actual outstanding
  principal up to today, rebuilt from the payments (each ledger row has
  the outstanding after it), then the projected balance from the
  remaining repayment schedule (rate changes applied). A loan without an
  EMI schedule has no projection - its balance stays as it is.
"""
from bisect import bisect_right
from datetime import date
from decimal import Decimal
from typing import Optional

from app.constants.financial_overview import (
    TIMELINE_DEFAULT_MONTHS_AHEAD,
    TIMELINE_MONTH_MAX_MONTHS,
    TIMELINE_QUARTER_MAX_MONTHS,
    TimelineStep,
)
from app.constants.liability import LiabilityStatus, LiabilityType
from app.constants.recurring_transaction import RecurringStatus
from app.utils.income_expense_calculator import calculate_percentage, money
from app.utils.report_period import count_whole_months, month_end, shift_months

ZERO = Decimal("0")


def to_decimal(value) -> Decimal:
    return Decimal(str(value or 0))


def is_active(item: dict) -> bool:
    return item["status"] == LiabilityStatus.ACTIVE


def has_emi_due(item: dict) -> bool:
    """An active loan with an EMI schedule and something left to repay."""
    return is_active(item) and item["has_schedule"] and not item["is_fully_paid"]


# -----------------------------
# Loans
# -----------------------------
def loan_line(item: dict, total_outstanding: Decimal) -> dict:
    """One liability of the list - the fields the tab shows."""
    outstanding = to_decimal(item["outstanding_principal"])
    auto_pay = item.get("auto_pay")
    return {
        "id": str(item["id"]),
        "name": item["name"],
        "liability_type": item["liability_type"],
        "lender_name": item["lender_name"],
        "status": item["status"],
        "closed_date": item["closed_date"],
        "start_date": item["start_date"],
        "principal_amount": money(item["principal_amount"]),
        "outstanding_principal": money(outstanding),
        "principal_paid": money(item["principal_paid"]),
        "interest_paid": money(item["interest_paid"]),
        "charges_paid": money(item["charges_paid"]),
        "total_paid": money(item["total_paid"]),
        "progress_percentage": money(item["progress_percentage"]),
        "current_interest_rate": to_decimal(item["current_interest_rate"]),
        "monthly_emi": money(item["monthly_emi"]) if item["monthly_emi"] is not None else None,
        "has_schedule": item["has_schedule"],
        "is_fully_paid": item["is_fully_paid"],
        "next_due_date": item["next_due_date"],
        "days_to_next_due": item["days_to_next_due"],
        "overdue_emis": item["overdue_emis"],
        "is_overdue": item["is_overdue"],
        "is_due_soon": item["is_due_soon"],
        "remaining_emis": item["remaining_emis"],
        "remaining_interest": money(item["remaining_interest"]) if item["remaining_interest"] is not None else None,
        "projected_end_date": item["projected_end_date"],
        "is_auto_pay": bool(auto_pay and auto_pay["status"] == RecurringStatus.ACTIVE),
        # share of the outstanding of the active liabilities
        "share_percentage": calculate_percentage(outstanding, total_outstanding) if is_active(item) else money(0),
    }


# -----------------------------
# Summary
# -----------------------------
def summarize(items: list[dict]) -> dict:
    """Totals of the active liabilities (closed ones are only counted)."""
    active = [x for x in items if is_active(x)]

    def total(key):
        return sum((to_decimal(x[key]) for x in active), ZERO)

    borrowed = total("principal_amount")
    outstanding = total("outstanding_principal")
    principal_paid = total("principal_paid")
    interest_paid = total("interest_paid")
    remaining_interest = total("remaining_interest")
    weighted_rate = sum(
        (to_decimal(x["outstanding_principal"]) * to_decimal(x["current_interest_rate"]) for x in active),
        ZERO,
    )

    # the last loan to be repaid - unknown while a loan without a schedule is open
    open_ended = [x for x in active if not x["has_schedule"] and to_decimal(x["outstanding_principal"]) > 0]
    end_dates = [x["projected_end_date"] for x in active if has_emi_due(x) and x["projected_end_date"]]
    last_emi_date = max(end_dates) if end_dates else None
    debt_free_date = last_emi_date if not open_ended else None

    return {
        "active_count": len(active),
        "closed_count": len(items) - len(active),
        "total_borrowed": money(borrowed),
        "total_outstanding": money(outstanding),
        "principal_repaid": money(principal_paid),
        "repaid_percentage": calculate_percentage(principal_paid, borrowed),
        "interest_paid": money(interest_paid),
        "charges_paid": money(total("charges_paid")),
        "total_paid": money(total("total_paid")),
        "total_monthly_emi": money(
            sum((to_decimal(x["monthly_emi"]) for x in active if has_emi_due(x)), ZERO)
        ),
        "remaining_interest": money(remaining_interest),
        # paid so far + still to pay as per the schedule
        "lifetime_interest": money(interest_paid + remaining_interest),
        # weighted by the outstanding principal, at the rate in force today
        "average_interest_rate": money(weighted_rate / outstanding if outstanding > 0 else 0),
        # last EMI of the loans with a schedule
        "last_emi_date": last_emi_date,
        "debt_free_date": debt_free_date,
        "open_ended_count": len(open_ended),
        "overdue_count": len([x for x in active if x["is_overdue"]]),
        "overdue_emis": sum(int(x["overdue_emis"] or 0) for x in active),
        "due_soon_count": len([x for x in active if x["is_due_soon"]]),
    }


def build_type_breakdown(items: list[dict]) -> list[dict]:
    """Outstanding principal and EMI of the active liabilities per type (biggest first)."""
    active = [x for x in items if is_active(x)]
    total = sum((to_decimal(x["outstanding_principal"]) for x in active), ZERO)

    result = []
    for liability_type in LiabilityType.ALL:
        rows = [x for x in active if x["liability_type"] == liability_type]
        if not rows:
            continue
        amount = sum((to_decimal(x["outstanding_principal"]) for x in rows), ZERO)
        result.append({
            "liability_type": liability_type,
            "amount": money(amount),
            "count": len(rows),
            "monthly_emi": money(sum((to_decimal(x["monthly_emi"]) for x in rows if has_emi_due(x)), ZERO)),
            "share_percentage": calculate_percentage(amount, total),
        })
    result.sort(key=lambda x: (-x["amount"], LiabilityType.ALL.index(x["liability_type"])))
    return result


# -----------------------------
# Balance timeline
# -----------------------------
def balance_on(history: list[tuple], principal, start_date: date, value_date: date) -> Decimal:
    """
    Outstanding principal at the end of `value_date`.
    history: (payment date, outstanding after) in ledger order.
    """
    if value_date < start_date:
        return money(0)
    index = bisect_right([row[0] for row in history], value_date)
    if index == 0:
        return money(principal)
    return money(history[index - 1][1])


def projected_balance(schedule: list[tuple], outstanding, value_date: date) -> Decimal:
    """
    Outstanding principal at `value_date` as per the remaining schedule.
    schedule: (due date, closing balance), soonest first.
    """
    index = bisect_right([row[0] for row in schedule], value_date)
    if index == 0:
        return money(outstanding)
    return money(schedule[index - 1][1])


def timeline_step(first: date, last: date) -> str:
    months = count_whole_months(first, last)
    if months <= TIMELINE_MONTH_MAX_MONTHS:
        return TimelineStep.MONTH
    if months <= TIMELINE_QUARTER_MAX_MONTHS:
        return TimelineStep.QUARTER
    return TimelineStep.YEAR


def timeline_dates(first: date, last: date, today: date, step: str) -> list[tuple[date, bool]]:
    """
    (date, is projected) of every point: the period ends before today,
    today, then the period ends after today. The month of `last` is always
    a point, so the chart reaches the end of the last loan.
    """
    step_months = TimelineStep.MONTHS[step]
    last_end = month_end(last)
    ends = []
    cursor = month_end(first)
    while cursor <= last_end:
        if cursor.month % step_months == 0 or cursor == last_end:
            ends.append(cursor)
        cursor = month_end(shift_months(cursor.replace(day=1), 1))

    return (
        [(value, False) for value in ends if value < today]
        + [(today, False)]
        + [(value, True) for value in ends if value > today]
    )


def point_label(value: date, step: str, is_today: bool) -> str:
    if is_today:
        return "Today"
    if step == TimelineStep.YEAR:
        return value.strftime("%Y")
    return value.strftime("%b %Y")


def loan_balance(loan: dict, value: date, projected: bool) -> Decimal:
    """Balance of one loan of build_timeline at `value` - 0 before it is taken."""
    if value < loan["start_date"]:
        return money(0)
    if projected:
        return projected_balance(loan["schedule"], loan["outstanding_principal"], value)
    return balance_on(loan["history"], loan["principal_amount"], loan["start_date"], value)


def build_timeline(loans: list[dict], today: date) -> dict:
    """
    Balance of every loan over time, stacked:
    loans: {id, name, liability_type, start_date, principal_amount,
            outstanding_principal, projected_end_date, history, schedule}
    Actual up to today, projected after (is_projected).
    """
    series = [
        {"id": str(x["id"]), "name": x["name"], "liability_type": x["liability_type"]}
        for x in loans
    ]
    if not loans:
        return {
            "step": TimelineStep.MONTH,
            "start_date": None,
            "end_date": None,
            "today_index": None,
            "series": series,
            "points": [],
        }

    first = min(x["start_date"] for x in loans)
    end_dates = [x["projected_end_date"] for x in loans if x["projected_end_date"]]
    last = max(end_dates + [today]) if end_dates else shift_months(today, TIMELINE_DEFAULT_MONTHS_AHEAD)
    step = timeline_step(min(first, today), last)

    points = []
    today_index: Optional[int] = None
    for value, projected in timeline_dates(min(first, today), last, today, step):
        balances = [loan_balance(x, value, projected) for x in loans]
        is_today = value == today and not projected
        if is_today:
            today_index = len(points)
        points.append({
            "key": value.isoformat(),
            "label": point_label(value, step, is_today),
            "point_date": value,
            "is_projected": projected,
            "balances": balances,
            "total": money(sum(balances, ZERO)),
        })

    return {
        "step": step,
        "start_date": first,
        "end_date": last,
        "today_index": today_index,
        "series": series,
        "points": points,
    }
