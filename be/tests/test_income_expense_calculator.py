from datetime import date
from decimal import Decimal

from app.utils.income_expense_calculator import (
    build_account_breakdown,
    build_breakdown,
    build_matrix,
    build_trend,
    calculate_savings_rate,
    summarize,
)
from app.utils.report_period import build_buckets


def row(txn_date, category_id, subcategory_id=None, income="0", expense="0", account_id=1, income_count=None, expense_count=None):
    """One row of transaction totals, as loaded by IncomeExpenseReportService.load_rows."""
    names = {1: "Food", 2: "Household", 3: "Salary"}
    sub_names = {1: "Groceries", 2: "Dining Out", 3: "Cleaning"}
    return {
        "txn_date": date.fromisoformat(txn_date),
        "account_id": account_id,
        "account_name": {1: "HDFC Savings", 2: "Cash", None: None}[account_id],
        "category_id": category_id,
        "category_name": names[category_id],
        "subcategory_id": subcategory_id,
        "subcategory_name": sub_names.get(subcategory_id),
        "income": Decimal(income),
        "expense": Decimal(expense),
        "income_count": income_count if income_count is not None else (1 if Decimal(income) else 0),
        "expense_count": expense_count if expense_count is not None else (1 if Decimal(expense) else 0),
    }


ROWS = [
    row("2025-04-02", 1, 1, expense="4000"),
    row("2025-04-10", 1, 2, expense="3500"),
    # refund of a dining bill - income, does not reduce the expense
    row("2025-04-12", 1, 2, income="500"),
    row("2025-04-15", 2, 3, expense="1200", account_id=2),
    row("2025-04-16", 2, None, expense="300"),
    row("2025-04-01", 3, None, income="80000"),
    row("2025-05-03", 1, 1, expense="6000", expense_count=2),
]

PREVIOUS_ROWS = [
    row("2025-03-02", 1, 1, expense="5000"),
    # not used this period
    row("2025-03-20", 2, 3, expense="700"),
    row("2025-03-01", 3, None, income="75000"),
]


def amounts(lines, name_key="category_name"):
    return {x[name_key]: x["amount"] for x in lines}


# -----------------------------
# Summary
# -----------------------------
def test_summarize_totals_and_averages():
    result = summarize(ROWS, Decimal("2"))
    assert result["income"] == Decimal("80500.00")
    assert result["expense"] == Decimal("15000.00")
    assert result["savings"] == Decimal("65500.00")
    assert result["savings_rate"] == Decimal("81.37")
    assert result["average_monthly_income"] == Decimal("40250.00")
    assert result["average_monthly_expense"] == Decimal("7500.00")
    assert result["income_count"] == 2
    assert result["expense_count"] == 6


def test_summarize_without_rows():
    result = summarize([], Decimal("1"))
    assert result["income"] == result["expense"] == result["savings"] == Decimal("0")
    assert result["savings_rate"] is None
    assert result["income_count"] == result["expense_count"] == 0


def test_summarize_without_months_has_no_average():
    assert summarize(ROWS, Decimal("0"))["average_monthly_expense"] == Decimal("0")


def test_savings_rate():
    assert calculate_savings_rate(Decimal("100000"), Decimal("25000")) == Decimal("25.00")
    # spent more than earned
    assert calculate_savings_rate(Decimal("10000"), Decimal("-5000")) == Decimal("-50.00")
    assert calculate_savings_rate(Decimal("0"), Decimal("-5000")) is None


# -----------------------------
# Trend
# -----------------------------
def test_trend_adds_rows_to_their_bucket_and_keeps_empty_buckets():
    buckets = build_buckets(date(2025, 4, 1), date(2025, 6, 30), "MONTH", 4)
    trend = build_trend(ROWS, buckets)

    assert [x["label"] for x in trend] == ["Apr 2025", "May 2025", "Jun 2025"]
    assert [(x["income"], x["expense"], x["savings"]) for x in trend] == [
        (Decimal("80500.00"), Decimal("9000.00"), Decimal("71500.00")),
        (Decimal("0.00"), Decimal("6000.00"), Decimal("-6000.00")),
        (Decimal("0.00"), Decimal("0.00"), Decimal("0.00")),
    ]
    assert trend[0]["start_date"] == date(2025, 4, 1)


def test_trend_ignores_rows_outside_the_buckets():
    buckets = build_buckets(date(2025, 5, 1), date(2025, 5, 31), "MONTH", 4)
    assert build_trend(ROWS, buckets)[0]["expense"] == Decimal("6000.00")


# -----------------------------
# Category breakdown
# -----------------------------
def test_expense_breakdown_biggest_first_with_share():
    result = build_breakdown(ROWS, "EXPENSE")

    assert [x["category_name"] for x in result] == ["Food", "Household"]
    food, household = result
    assert food["amount"] == Decimal("13500.00")
    assert food["share_percentage"] == Decimal("90.00")
    assert food["transactions_count"] == 4
    # not compared
    assert food["previous_amount"] is None
    assert amounts(food["subcategories"], "subcategory_name") == {
        "Groceries": Decimal("10000.00"),
        "Dining Out": Decimal("3500.00"),
    }
    # a sub category share is of the flow total too
    assert food["subcategories"][0]["share_percentage"] == Decimal("66.67")
    # transactions without a sub category are a line of their own
    assert amounts(household["subcategories"], "subcategory_name") == {
        "Cleaning": Decimal("1200.00"),
        None: Decimal("300.00"),
    }


def test_income_breakdown_includes_refunds_of_expense_categories():
    result = build_breakdown(ROWS, "INCOME")
    assert amounts(result) == {"Salary": Decimal("80000.00"), "Food": Decimal("500.00")}
    assert result[0]["share_percentage"] == Decimal("99.38")


def test_breakdown_with_comparison():
    result = build_breakdown(ROWS, "EXPENSE", PREVIOUS_ROWS)
    food, household = result

    assert food["previous_amount"] == Decimal("5000.00")
    assert household["previous_amount"] == Decimal("700.00")
    subs = {x["subcategory_name"]: x for x in household["subcategories"]}
    assert subs["Cleaning"]["previous_amount"] == Decimal("700.00")
    # new this period
    assert subs[None]["previous_amount"] == Decimal("0.00")
    # no income of Household in either period - not listed for income
    assert "Household" not in amounts(build_breakdown(ROWS, "INCOME", PREVIOUS_ROWS))


def test_breakdown_lists_categories_used_in_the_compared_period_only():
    current = [row("2025-04-02", 1, 1, expense="4000")]
    result = build_breakdown(current, "EXPENSE", PREVIOUS_ROWS)

    assert [x["category_name"] for x in result] == ["Food", "Household"]
    household = result[1]
    assert household["amount"] == Decimal("0.00")
    assert household["share_percentage"] == Decimal("0.00")
    assert household["transactions_count"] == 0
    assert household["previous_amount"] == Decimal("700.00")


def test_breakdown_without_rows():
    assert build_breakdown([], "EXPENSE") == []
    assert build_breakdown([], "EXPENSE", []) == []


# -----------------------------
# Category x period table
# -----------------------------
def test_matrix_amounts_per_column_with_totals():
    buckets = build_buckets(date(2025, 4, 1), date(2025, 5, 31), "MONTH", 4)
    matrix = build_matrix(ROWS, buckets, "EXPENSE")

    assert matrix["flow"] == "EXPENSE"
    assert [x["label"] for x in matrix["columns"]] == ["Apr 2025", "May 2025"]
    assert [x["category_name"] for x in matrix["rows"]] == ["Food", "Household"]

    food = matrix["rows"][0]
    assert food["amounts"] == [Decimal("7500.00"), Decimal("6000.00")]
    assert food["total"] == Decimal("13500.00")
    groceries = food["subcategories"][0]
    assert (groceries["subcategory_name"], groceries["amounts"], groceries["total"]) == (
        "Groceries",
        [Decimal("4000.00"), Decimal("6000.00")],
        Decimal("10000.00"),
    )

    assert matrix["totals"] == [Decimal("9000.00"), Decimal("6000.00")]
    assert matrix["total"] == Decimal("15000.00")


def test_income_matrix():
    buckets = build_buckets(date(2025, 4, 1), date(2025, 5, 31), "MONTH", 4)
    matrix = build_matrix(ROWS, buckets, "INCOME")
    assert [(x["category_name"], x["total"]) for x in matrix["rows"]] == [
        ("Salary", Decimal("80000.00")),
        ("Food", Decimal("500.00")),
    ]
    assert matrix["totals"] == [Decimal("80500.00"), Decimal("0.00")]


def test_empty_matrix_keeps_the_columns():
    buckets = build_buckets(date(2025, 4, 1), date(2025, 5, 31), "MONTH", 4)
    matrix = build_matrix([], buckets, "EXPENSE")
    assert matrix["rows"] == []
    assert matrix["totals"] == [Decimal("0.00"), Decimal("0.00")]
    assert matrix["total"] == Decimal("0.00")
    assert len(matrix["columns"]) == 2


# -----------------------------
# Accounts
# -----------------------------
def test_account_breakdown():
    result = build_account_breakdown(ROWS)
    assert [x["account_name"] for x in result] == ["HDFC Savings", "Cash"]

    hdfc, cash = result
    assert (hdfc["income"], hdfc["expense"], hdfc["savings"]) == (
        Decimal("80500.00"),
        Decimal("13800.00"),
        Decimal("66700.00"),
    )
    assert (hdfc["income_count"], hdfc["expense_count"]) == (2, 5)
    assert (cash["income"], cash["expense"], cash["savings"]) == (
        Decimal("0.00"),
        Decimal("1200.00"),
        Decimal("-1200.00"),
    )


def test_account_breakdown_keeps_transactions_without_account():
    result = build_account_breakdown([row("2025-04-02", 1, 1, expense="100", account_id=None)])
    assert result[0]["account_id"] is None
    assert result[0]["expense"] == Decimal("100.00")
