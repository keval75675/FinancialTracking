"""
Pure income / expense maths for the financial overview (no database access).

Works on rows of transaction totals per (date, account, category, sub
category) - see IncomeExpenseReportService.load_rows:

    {txn_date, account_id, account_name, category_id, category_name,
     subcategory_id, subcategory_name, income, expense, income_count,
     expense_count}

Same rules as the dashboard: income is the sum of the positive amounts,
expense the sum of the negative amounts (as a positive number) - a refund
is income, it does not reduce the expense. Savings = income - expense.
"""
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from app.constants.financial_overview import CashFlowType
from app.utils.report_period import bucket_finder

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


def calculate_savings_rate(income, savings) -> Optional[Decimal]:
    """Savings as % of income - None without income."""
    if Decimal(income) <= 0:
        return None
    return calculate_percentage(savings, income)


def flow_amount(row: dict, flow: str) -> Decimal:
    return Decimal(row["income"] if flow == CashFlowType.INCOME else row["expense"])


def flow_count(row: dict, flow: str) -> int:
    return int(row["income_count"] if flow == CashFlowType.INCOME else row["expense_count"])


# -----------------------------
# Summary
# -----------------------------
def summarize(rows: list[dict], months: Decimal) -> dict:
    """
    Totals of the rows. months: length of the range in months (see
    report_period.count_months) - used for the averages per month.
    """
    income = sum((Decimal(row["income"]) for row in rows), ZERO)
    expense = sum((Decimal(row["expense"]) for row in rows), ZERO)
    savings = income - expense
    months = Decimal(months)

    def per_month(value):
        return money(value / months) if months > 0 else money(0)

    return {
        "income": money(income),
        "expense": money(expense),
        "savings": money(savings),
        "savings_rate": calculate_savings_rate(income, savings),
        "average_monthly_income": per_month(income),
        "average_monthly_expense": per_month(expense),
        "income_count": sum(int(row["income_count"]) for row in rows),
        "expense_count": sum(int(row["expense_count"]) for row in rows),
    }


# -----------------------------
# Trend
# -----------------------------
def build_trend(rows: list[dict], buckets: list[dict]) -> list[dict]:
    """Income / expense / savings of every bucket - buckets without transactions are 0."""
    find = bucket_finder(buckets)
    income = [ZERO] * len(buckets)
    expense = [ZERO] * len(buckets)

    for row in rows:
        index = find(row["txn_date"])
        if index is None:
            continue
        income[index] += Decimal(row["income"])
        expense[index] += Decimal(row["expense"])

    return [
        {
            **bucket,
            "income": money(income[index]),
            "expense": money(expense[index]),
            "savings": money(income[index] - expense[index]),
        }
        for index, bucket in enumerate(buckets)
    ]


# -----------------------------
# Category breakdown
# -----------------------------
def group_by_category(rows: list[dict], flow: str) -> dict:
    """{category_id: {name, amount, count, subcategories: {subcategory_id: {name, amount, count}}}}"""
    groups = {}
    for row in rows:
        amount = flow_amount(row, flow)
        if amount == 0:
            continue

        group = groups.setdefault(row["category_id"], {
            "name": row["category_name"],
            "amount": ZERO,
            "count": 0,
            "subcategories": {},
        })
        group["amount"] += amount
        group["count"] += flow_count(row, flow)

        sub = group["subcategories"].setdefault(row["subcategory_id"], {
            "name": row["subcategory_name"],
            "amount": ZERO,
            "count": 0,
        })
        sub["amount"] += amount
        sub["count"] += flow_count(row, flow)
    return groups


def sort_key(item: dict, name_key: str):
    """Biggest first; then biggest in the compared period; then by name."""
    return (
        -item["amount"],
        -(item["previous_amount"] or ZERO),
        (item[name_key] or "").lower(),
    )


def breakdown_line(current: Optional[dict], previous: Optional[dict], total: Decimal, compared: bool) -> dict:
    amount = current["amount"] if current else ZERO
    return {
        "amount": money(amount),
        "share_percentage": calculate_percentage(amount, total),
        "transactions_count": current["count"] if current else 0,
        "previous_amount": money(previous["amount"] if previous else ZERO) if compared else None,
    }


def build_breakdown(
    rows: list[dict],
    flow: str,
    previous_rows: Optional[list[dict]] = None,
) -> list[dict]:
    """
    Amount of every category (and its sub categories) for one flow,
    biggest first, with its share of the flow total and - when compared
    (previous_rows given) - the amount of the compared period. Categories
    used in the compared period only are listed with amount 0.
    """
    compared = previous_rows is not None
    current = group_by_category(rows, flow)
    previous = group_by_category(previous_rows or [], flow)
    total = sum((group["amount"] for group in current.values()), ZERO)

    result = []
    for category_id in set(current) | set(previous):
        now = current.get(category_id)
        before = previous.get(category_id)

        now_subs = now["subcategories"] if now else {}
        before_subs = before["subcategories"] if before else {}
        subcategories = [
            {
                "subcategory_id": subcategory_id,
                "subcategory_name": (now_subs.get(subcategory_id) or before_subs.get(subcategory_id))["name"],
                **breakdown_line(
                    now_subs.get(subcategory_id),
                    before_subs.get(subcategory_id),
                    total,
                    compared,
                ),
            }
            for subcategory_id in set(now_subs) | set(before_subs)
        ]
        subcategories.sort(key=lambda x: sort_key(x, "subcategory_name"))

        result.append({
            "category_id": category_id,
            "category_name": (now or before)["name"],
            **breakdown_line(now, before, total, compared),
            "subcategories": subcategories,
        })

    result.sort(key=lambda x: sort_key(x, "category_name"))
    return result


# -----------------------------
# Category x period table
# -----------------------------
def build_matrix(rows: list[dict], buckets: list[dict], flow: str) -> dict:
    """
    Amount of every category / sub category in every bucket for one flow:
    {columns, rows: [{category..., amounts, total, subcategories}], totals, total}
    Rows biggest total first.
    """
    find = bucket_finder(buckets)
    size = len(buckets)
    categories = {}

    for row in rows:
        amount = flow_amount(row, flow)
        if amount == 0:
            continue
        index = find(row["txn_date"])
        if index is None:
            continue

        category = categories.setdefault(row["category_id"], {
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "amounts": [ZERO] * size,
            "subcategories": {},
        })
        category["amounts"][index] += amount

        sub = category["subcategories"].setdefault(row["subcategory_id"], {
            "subcategory_id": row["subcategory_id"],
            "subcategory_name": row["subcategory_name"],
            "amounts": [ZERO] * size,
        })
        sub["amounts"][index] += amount

    def finish(line: dict) -> dict:
        amounts = line["amounts"]
        return {
            **line,
            "amounts": [money(value) for value in amounts],
            "total": money(sum(amounts, ZERO)),
        }

    result = []
    for category in categories.values():
        subcategories = [finish(sub) for sub in category.pop("subcategories").values()]
        subcategories.sort(key=lambda x: (-x["total"], (x["subcategory_name"] or "").lower()))
        result.append({**finish(category), "subcategories": subcategories})

    result.sort(key=lambda x: (-x["total"], (x["category_name"] or "").lower()))

    totals = [
        money(sum((category["amounts"][index] for category in result), ZERO))
        for index in range(size)
    ]
    return {
        "flow": flow,
        "columns": buckets,
        "rows": result,
        "totals": totals,
        "total": money(sum(totals, ZERO)),
    }


# -----------------------------
# Accounts
# -----------------------------
def build_account_breakdown(rows: list[dict]) -> list[dict]:
    """Income / expense / savings per account - most money moved first."""
    accounts = {}
    for row in rows:
        account = accounts.setdefault(row["account_id"], {
            "account_id": row["account_id"],
            "account_name": row["account_name"],
            "income": ZERO,
            "expense": ZERO,
            "income_count": 0,
            "expense_count": 0,
        })
        account["income"] += Decimal(row["income"])
        account["expense"] += Decimal(row["expense"])
        account["income_count"] += int(row["income_count"])
        account["expense_count"] += int(row["expense_count"])

    result = [
        {
            **account,
            "income": money(account["income"]),
            "expense": money(account["expense"]),
            "savings": money(account["income"] - account["expense"]),
        }
        for account in accounts.values()
    ]
    result.sort(key=lambda x: (-(x["income"] + x["expense"]), (x["account_name"] or "").lower()))
    return result
