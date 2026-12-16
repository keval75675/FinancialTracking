from datetime import date
from decimal import Decimal

import pytest

from app.constants.financial_overview import MAX_PAGE_SIZE, TOP_TRANSACTIONS_LIMIT
from app.models.models import Account, Category, Transaction, User
from app.services.income_expense_report_service import IncomeExpenseReportService
from app.utils.report_period import financial_year_start

API = "/financial-overview/income-expense"

APRIL_MAY = {"period": "CUSTOM", "from_date": "2025-04-01", "to_date": "2025-05-31"}


# -----------------------------
# Helpers
# -----------------------------
def add_txn(db_session, txn_date, amount, category_id, subcategory_id=None, user_id=1, account_id=1, description="test"):
    txn = Transaction(
        txn_date=date.fromisoformat(txn_date),
        description=description,
        amount=Decimal(str(amount)),
        category_id=category_id,
        subcategory_id=subcategory_id,
        account_id=account_id,
        user_id=user_id,
    )
    db_session.add(txn)
    db_session.commit()
    return txn


def report(client, **params):
    response = client.get(API, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def transactions(client, **params):
    response = client.get(f"{API}/transactions", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def dec(value):
    return Decimal(value) if value is not None else None


def summary_of(data, key="summary"):
    return {k: dec(data[key][k]) for k in ("income", "expense", "savings")}


@pytest.fixture()
def transfer(seed, db_session):
    """A category excluded from reports (like the default Transfer)."""
    category = Category(
        id=10,
        name="Transfer",
        type_id=seed["expense_type_id"],
        user_id=1,
        include_in_reports=False,
    )
    db_session.add(category)
    db_session.commit()
    return category.id


@pytest.fixture()
def cash_account(seed, db_session):
    account = Account(id=2, name="Cash", user_id=1, opening_balance=0, current_balance=0)
    db_session.add(account)
    db_session.commit()
    return account.id


@pytest.fixture()
def transactions_data(seed, db_session, transfer, cash_account):
    """April / May 2025 + March 2025 (the previous period) + April 2024 (last year)."""
    s = seed
    # April
    add_txn(db_session, "2025-04-01", 80000, s["salary_id"], description="Salary April")
    add_txn(db_session, "2025-04-02", -4000, s["food_id"], s["groceries_id"], description="DMart")
    add_txn(db_session, "2025-04-10", -3500, s["food_id"], s["dining_id"], description="Restaurant")
    add_txn(db_session, "2025-04-12", 500, s["food_id"], s["dining_id"], description="Refund")
    add_txn(db_session, "2025-04-15", -1200, s["household_id"], s["cleaning_id"], account_id=cash_account, description="Cleaner")
    add_txn(db_session, "2025-04-16", -300, s["household_id"], description="Bulbs")
    # May
    add_txn(db_session, "2025-05-01", 82000, s["salary_id"], description="Salary May")
    add_txn(db_session, "2025-05-03", -6000, s["food_id"], s["groceries_id"], description="BigBasket")
    # left out of the report
    add_txn(db_session, "2025-04-05", -20000, transfer, description="To savings")  # excluded from reports
    add_txn(db_session, "2025-04-06", -999, None, description="Uncategorized")  # no category
    add_txn(db_session, "2025-04-10", -999, s["food_id"], user_id=2, account_id=None)  # other user
    add_txn(db_session, "2025-06-01", -999, s["food_id"], s["groceries_id"])  # after the range
    # February / March (previous period of April - May)
    add_txn(db_session, "2025-03-01", 75000, s["salary_id"])
    add_txn(db_session, "2025-03-02", -5000, s["food_id"], s["groceries_id"])
    add_txn(db_session, "2025-02-20", -700, s["household_id"], s["cleaning_id"])
    # April / May 2024 (same period last year)
    add_txn(db_session, "2024-04-01", 70000, s["salary_id"])
    add_txn(db_session, "2024-05-10", -2500, s["food_id"], s["dining_id"])


# -----------------------------
# Report
# -----------------------------
def test_report_totals_follow_the_dashboard_rules(client, transactions_data):
    data = report(client, **APRIL_MAY)

    assert data["period"] == "CUSTOM"
    assert (data["start_date"], data["end_date"]) == ("2025-04-01", "2025-05-31")
    assert data["label"] == "Apr 2025 - May 2025"
    # transfer (excluded from reports), uncategorized, other user and June left out
    assert summary_of(data) == {
        "income": Decimal("162500.00"),  # salaries + refund
        "expense": Decimal("15000.00"),  # refund does not reduce the expense
        "savings": Decimal("147500.00"),
    }
    assert dec(data["summary"]["savings_rate"]) == Decimal("90.77")
    assert dec(data["summary"]["average_monthly_expense"]) == Decimal("7500.00")
    assert (data["summary"]["income_count"], data["summary"]["expense_count"]) == (3, 5)
    assert data["include_in_reports"] is False


def test_include_in_reports_counts_excluded_categories_but_not_uncategorized(client, transactions_data, transfer):
    data = report(client, **APRIL_MAY, include_in_reports=True)

    assert dec(data["summary"]["expense"]) == Decimal("35000.00")  # + transfer, never the uncategorized 999
    assert data["include_in_reports"] is True
    assert "Transfer" in [x["category_name"] for x in data["expense_categories"]]


def test_account_filter(client, transactions_data, cash_account):
    data = report(client, **APRIL_MAY, account_id=cash_account)

    assert summary_of(data) == {
        "income": Decimal("0.00"),
        "expense": Decimal("1200.00"),
        "savings": Decimal("-1200.00"),
    }
    assert data["summary"]["savings_rate"] is None
    assert data["account_id"] == cash_account
    assert [x["account_name"] for x in data["accounts"]] == ["Cash"]


def test_compared_with_the_previous_period(client, transactions_data):
    data = report(client, **APRIL_MAY)

    # two whole months -> the two months before
    assert data["compare"] == "PREVIOUS_PERIOD"
    assert (data["compare_start_date"], data["compare_end_date"]) == ("2025-02-01", "2025-03-31")
    assert data["compare_label"] == "Feb 2025 - Mar 2025"
    assert summary_of(data, "comparison") == {
        "income": Decimal("75000.00"),
        "expense": Decimal("5700.00"),
        "savings": Decimal("69300.00"),
    }

    previous = {x["category_name"]: dec(x["previous_amount"]) for x in data["expense_categories"]}
    assert previous == {"Food": Decimal("5000.00"), "Household": Decimal("700.00")}


def test_compared_with_the_same_period_last_year(client, transactions_data):
    data = report(client, **APRIL_MAY, compare="SAME_PERIOD_LAST_YEAR")

    assert (data["compare_start_date"], data["compare_end_date"]) == ("2024-04-01", "2024-05-31")
    assert summary_of(data, "comparison") == {
        "income": Decimal("70000.00"),
        "expense": Decimal("2500.00"),
        "savings": Decimal("67500.00"),
    }


def test_not_compared(client, transactions_data):
    data = report(client, **APRIL_MAY, compare="NONE")

    assert data["comparison"] is None
    assert data["compare_start_date"] is None
    assert data["compare_label"] is None
    assert all(x["previous_amount"] is None for x in data["expense_categories"])


def test_trend_by_month(client, transactions_data):
    data = report(client, **APRIL_MAY, granularity="MONTH")

    assert data["granularity"] == "MONTH"
    assert data["matrix_granularity"] == "MONTH"
    assert [(x["label"], dec(x["income"]), dec(x["expense"]), dec(x["savings"])) for x in data["trend"]] == [
        ("Apr 2025", Decimal("80500.00"), Decimal("9000.00"), Decimal("71500.00")),
        ("May 2025", Decimal("82000.00"), Decimal("6000.00"), Decimal("76000.00")),
    ]


def test_auto_granularity_of_one_month_is_by_day_with_weekly_tables(client, transactions_data):
    data = report(client, period="CUSTOM", from_date="2025-04-01", to_date="2025-04-30")

    assert data["granularity"] == "DAY"
    assert len(data["trend"]) == 30
    # a column per day would be too wide
    assert data["matrix_granularity"] == "WEEK"
    assert data["expense_matrix"]["columns"][0]["label"] == "01 Apr - 06 Apr"
    assert dec(data["expense_matrix"]["total"]) == Decimal("9000.00")


def test_category_breakdown_and_tables(client, transactions_data):
    data = report(client, **APRIL_MAY, granularity="MONTH")

    expenses = data["expense_categories"]
    assert [(x["category_name"], dec(x["amount"]), dec(x["share_percentage"])) for x in expenses] == [
        ("Food", Decimal("13500.00"), Decimal("90.00")),
        ("Household", Decimal("1500.00"), Decimal("10.00")),
    ]
    household_subs = {x["subcategory_name"]: dec(x["amount"]) for x in expenses[1]["subcategories"]}
    assert household_subs == {"Cleaning": Decimal("1200.00"), None: Decimal("300.00")}

    incomes = {x["category_name"]: dec(x["amount"]) for x in data["income_categories"]}
    assert incomes == {"Salary": Decimal("162000.00"), "Food": Decimal("500.00")}

    matrix = data["expense_matrix"]
    assert matrix["flow"] == "EXPENSE"
    assert [x["label"] for x in matrix["columns"]] == ["Apr 2025", "May 2025"]
    assert [(x["category_name"], [dec(v) for v in x["amounts"]]) for x in matrix["rows"]] == [
        ("Food", [Decimal("7500.00"), Decimal("6000.00")]),
        ("Household", [Decimal("1500.00"), Decimal("0.00")]),
    ]
    assert [dec(v) for v in matrix["totals"]] == [Decimal("9000.00"), Decimal("6000.00")]
    assert dec(data["income_matrix"]["total"]) == Decimal("162500.00")


def test_accounts_and_biggest_expenses(client, transactions_data):
    data = report(client, **APRIL_MAY)

    assert [(x["account_name"], dec(x["expense"])) for x in data["accounts"]] == [
        ("HDFC Savings", Decimal("13800.00")),
        ("Cash", Decimal("1200.00")),
    ]

    top = data["top_expenses"]
    assert [(x["description"], dec(x["amount"])) for x in top] == [
        ("BigBasket", Decimal("6000.00")),
        ("DMart", Decimal("4000.00")),
        ("Restaurant", Decimal("3500.00")),
        ("Cleaner", Decimal("1200.00")),
        ("Bulbs", Decimal("300.00")),
    ]
    assert top[0]["category_name"] == "Food"
    assert top[0]["subcategory_name"] == "Groceries"
    assert top[0]["account_name"] == "HDFC Savings"
    assert top[3]["account_name"] == "Cash"


def test_biggest_expenses_are_limited(client, seed, db_session):
    for index in range(TOP_TRANSACTIONS_LIMIT + 3):
        add_txn(db_session, "2025-04-10", -(index + 1), seed["food_id"])

    top = report(client, **APRIL_MAY)["top_expenses"]
    assert len(top) == TOP_TRANSACTIONS_LIMIT
    assert dec(top[0]["amount"]) == Decimal(TOP_TRANSACTIONS_LIMIT + 3)


def test_report_without_transactions(client, seed):
    data = report(client, **APRIL_MAY, granularity="MONTH")

    assert summary_of(data) == {"income": Decimal("0"), "expense": Decimal("0"), "savings": Decimal("0")}
    assert data["summary"]["savings_rate"] is None
    assert [dec(x["expense"]) for x in data["trend"]] == [Decimal("0"), Decimal("0")]
    assert data["expense_categories"] == []
    assert data["expense_matrix"]["rows"] == []
    assert data["accounts"] == []
    assert data["top_expenses"] == []


def test_default_period_is_the_financial_year_to_date(client, seed):
    data = report(client)

    today = date.today()
    assert data["period"] == "FY_TO_DATE"
    assert data["start_date"] == financial_year_start(today, 4).isoformat()
    assert data["end_date"] == today.isoformat()
    assert data["compare"] == "PREVIOUS_PERIOD"
    assert data["financial_year_start_month"] == 4


@pytest.mark.parametrize(
    "params, message",
    [
        ({"period": "LAST_WEEK"}, "period must be one of"),
        ({"period": "CUSTOM"}, "from_date and to_date are required"),
        ({"period": "CUSTOM", "from_date": "2025-05-01", "to_date": "2025-04-01"}, "before or equal"),
        ({"compare": "LAST_DECADE"}, "compare must be one of"),
        ({"granularity": "HOUR"}, "granularity must be one of"),
        (
            {"period": "CUSTOM", "from_date": "2020-01-01", "to_date": "2025-12-31", "granularity": "DAY"},
            "group by a longer period",
        ),
    ],
)
def test_invalid_report_requests(client, seed, params, message):
    response = client.get(API, params=params)
    assert response.status_code == 400
    assert message in response.json()["detail"]


# -----------------------------
# Service (today injected)
# -----------------------------
def test_preset_period_resolved_from_today(db_session, transactions_data):
    data = IncomeExpenseReportService.get_report(
        db_session,
        1,
        period="THIS_MONTH",
        today=date(2025, 4, 15),
    )

    assert (data["start_date"], data["end_date"]) == (date(2025, 4, 1), date(2025, 4, 15))
    # 1 - 15 Apr compared with 1 - 15 Mar
    assert (data["compare_start_date"], data["compare_end_date"]) == (date(2025, 3, 1), date(2025, 3, 15))
    # the 300 of 16 Apr is after today
    assert data["summary"]["expense"] == Decimal("8700.00")
    assert data["comparison"]["expense"] == Decimal("5000.00")
    # half a month so far
    assert data["summary"]["average_monthly_expense"] == Decimal("17400.00")


def test_financial_year_start_month_of_the_user(db_session, transactions_data):
    db_session.get(User, 1).financial_year_start_month = 1
    db_session.commit()

    data = IncomeExpenseReportService.get_report(db_session, 1, period="FY_TO_DATE", today=date(2025, 5, 31))
    assert data["start_date"] == date(2025, 1, 1)
    assert data["financial_year_start_month"] == 1


def test_financial_year_start_month_defaults_to_april(db_session, seed):
    db_session.get(User, 1).financial_year_start_month = None
    db_session.commit()
    assert IncomeExpenseReportService.get_financial_year_start_month(db_session, 1) == 4
    # unknown user
    assert IncomeExpenseReportService.get_financial_year_start_month(db_session, 99) == 4


def test_summary_of_a_preset_period(db_session, transactions_data):
    data = IncomeExpenseReportService.get_summary(db_session, 1, "FY_TO_DATE", today=date(2025, 5, 31))

    assert data["label"] == "Apr 2025 - May 2025"
    assert data["summary"]["income"] == Decimal("162500.00")
    assert (data["compare_start_date"], data["compare_end_date"]) == (date(2024, 4, 1), date(2024, 5, 31))
    assert data["comparison"]["expense"] == Decimal("2500.00")


# -----------------------------
# Drill-down transactions
# -----------------------------
def test_transactions_of_a_category(client, transactions_data, seed):
    data = transactions(client, from_date="2025-04-01", to_date="2025-05-31", flow="EXPENSE", category_id=seed["food_id"])

    assert data["total"] == 3
    assert dec(data["total_amount"]) == Decimal("13500.00")
    # newest first; amounts always positive
    assert [(x["txn_date"], x["description"], dec(x["amount"])) for x in data["items"]] == [
        ("2025-05-03", "BigBasket", Decimal("6000.00")),
        ("2025-04-10", "Restaurant", Decimal("3500.00")),
        ("2025-04-02", "DMart", Decimal("4000.00")),
    ]
    assert data["items"][0]["category_name"] == "Food"
    assert data["items"][0]["subcategory_name"] == "Groceries"
    assert data["items"][0]["account_name"] == "HDFC Savings"


def test_transactions_totals_match_the_report(client, transactions_data):
    report_data = report(client, **APRIL_MAY)

    for flow, key in (("EXPENSE", "expense"), ("INCOME", "income")):
        data = transactions(client, from_date="2025-04-01", to_date="2025-05-31", flow=flow)
        assert dec(data["total_amount"]) == dec(report_data["summary"][key])


def test_transactions_of_a_sub_category_or_without_one(client, transactions_data, seed):
    base = {"from_date": "2025-04-01", "to_date": "2025-05-31", "flow": "EXPENSE", "category_id": seed["household_id"]}

    cleaning = transactions(client, **base, subcategory_id=seed["cleaning_id"])
    assert [x["description"] for x in cleaning["items"]] == ["Cleaner"]

    without = transactions(client, **base, without_subcategory=True)
    assert [x["description"] for x in without["items"]] == ["Bulbs"]


def test_income_transactions_include_refunds(client, transactions_data, seed):
    data = transactions(client, from_date="2025-04-01", to_date="2025-04-30", flow="INCOME", category_id=seed["food_id"])
    assert [(x["description"], dec(x["amount"])) for x in data["items"]] == [("Refund", Decimal("500.00"))]


def test_transactions_follow_the_report_filters(client, transactions_data, transfer, cash_account):
    base = {"from_date": "2025-04-01", "to_date": "2025-05-31", "flow": "EXPENSE"}

    # excluded category only with include_in_reports; uncategorized never
    descriptions = [x["description"] for x in transactions(client, **base, page_size=50)["items"]]
    assert "To savings" not in descriptions
    assert "Uncategorized" not in descriptions
    with_excluded = [x["description"] for x in transactions(client, **base, include_in_reports=True, page_size=50)["items"]]
    assert "To savings" in with_excluded
    assert "Uncategorized" not in with_excluded

    cash = transactions(client, **base, account_id=cash_account)
    assert [x["description"] for x in cash["items"]] == ["Cleaner"]


def test_transactions_paging_and_sorting(client, transactions_data):
    base = {"from_date": "2025-04-01", "to_date": "2025-05-31", "flow": "EXPENSE"}

    first = transactions(client, **base, page_size=2, sort_by="amount")
    assert (first["total"], first["page"], first["page_size"], first["total_pages"]) == (5, 1, 2, 3)
    assert [dec(x["amount"]) for x in first["items"]] == [Decimal("6000.00"), Decimal("4000.00")]
    # the total covers every page
    assert dec(first["total_amount"]) == Decimal("15000.00")

    last = transactions(client, **base, page_size=2, page=3, sort_by="amount")
    assert [dec(x["amount"]) for x in last["items"]] == [Decimal("300.00")]

    smallest = transactions(client, **base, page_size=1, sort_by="amount", sort_order="asc")
    assert smallest["items"][0]["description"] == "Bulbs"

    oldest = transactions(client, **base, page_size=1, sort_order="asc")
    assert oldest["items"][0]["description"] == "DMart"


def test_transactions_without_matches(client, seed):
    data = transactions(client, from_date="2025-04-01", to_date="2025-05-31", flow="EXPENSE")
    assert data["items"] == []
    assert (data["total"], data["total_pages"]) == (0, 0)
    assert dec(data["total_amount"]) == Decimal("0")


@pytest.mark.parametrize(
    "params, message",
    [
        ({"flow": "TRANSFER"}, "flow must be one of"),
        ({"flow": "EXPENSE", "from_date": "2025-06-01"}, "before or equal"),
        ({"flow": "EXPENSE", "sort_by": "description"}, "sort_by must be one of"),
        ({"flow": "EXPENSE", "sort_order": "up"}, "sort_order must be one of"),
        ({"flow": "EXPENSE", "subcategory_id": 1, "without_subcategory": True}, "not both"),
    ],
)
def test_invalid_transaction_requests(client, seed, params, message):
    response = client.get(
        f"{API}/transactions",
        params={"from_date": "2025-04-01", "to_date": "2025-05-31", **params},
    )
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_transaction_paging_limits(client, seed):
    base = {"from_date": "2025-04-01", "to_date": "2025-05-31", "flow": "EXPENSE"}
    assert client.get(f"{API}/transactions", params={**base, "page": 0}).status_code == 422
    assert client.get(f"{API}/transactions", params={**base, "page_size": MAX_PAGE_SIZE + 1}).status_code == 422
    # dates and flow are required
    assert client.get(f"{API}/transactions", params={"flow": "EXPENSE"}).status_code == 422
