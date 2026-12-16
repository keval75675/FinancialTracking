import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.models.budget import Budget
from app.models.models import Category, Transaction
from app.services.budget_report_service import BudgetReportService
from app.services.budget_service import BudgetService

API = "/budgets"


# -----------------------------
# Helpers
# -----------------------------
def create_budget(client, payload, **overrides):
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def add_txn(db_session, txn_date, amount, category_id, subcategory_id=None, user_id=1, account_id=1):
    txn = Transaction(
        txn_date=date.fromisoformat(txn_date),
        description="test",
        amount=Decimal(str(amount)),
        category_id=category_id,
        subcategory_id=subcategory_id,
        account_id=account_id,
        user_id=user_id,
    )
    db_session.add(txn)
    db_session.commit()
    return txn


def report(client, budget_id, as_of=None):
    params = {"as_of": as_of} if as_of else {}
    response = client.get(f"{API}/{budget_id}/report", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def get_budget(db_session, budget_id):
    db_session.expire_all()
    return BudgetService.get_by_id(db_session, uuid.UUID(budget_id), 1)


def spent_by_line(data):
    """{(category, sub category): spent} - easy to compare."""
    return {
        (x["category_name"], x["subcategory_name"]): Decimal(x["spent_amount"])
        for x in data["items"]
    }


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
def april_transactions(seed, db_session, transfer):
    """Food by sub category, Household as a whole, salary, transfers."""
    s = seed
    add_txn(db_session, "2025-04-02", -4000, s["food_id"], s["groceries_id"])
    add_txn(db_session, "2025-04-20", -5600, s["food_id"], s["groceries_id"])
    add_txn(db_session, "2025-04-10", -3500, s["food_id"], s["dining_id"])
    add_txn(db_session, "2025-04-12", 500, s["food_id"], s["dining_id"])  # refund
    add_txn(db_session, "2025-04-15", -1200, s["household_id"], s["cleaning_id"])
    add_txn(db_session, "2025-04-16", -300, s["household_id"])  # no sub category
    add_txn(db_session, "2025-04-25", -700, s["food_id"])  # Food, not budgeted line
    add_txn(db_session, "2025-04-01", 80000, s["salary_id"])
    add_txn(db_session, "2025-04-05", -20000, transfer)  # excluded from reports
    # outside April / other user - ignored
    add_txn(db_session, "2025-03-31", -999, s["food_id"], s["groceries_id"])
    add_txn(db_session, "2025-05-01", -999, s["food_id"], s["groceries_id"])
    add_txn(db_session, "2025-04-10", -999, s["food_id"], s["groceries_id"], user_id=2, account_id=None)


# -----------------------------
# Report - budget vs actual
# -----------------------------
def test_report_budget_vs_actual(client, budget_payload, april_transactions):
    created = create_budget(client, budget_payload)
    data = report(client, created["id"], "2025-04-15")

    assert data["budget_id"] == created["id"]
    assert data["budget_name"] == "Household Budget"
    assert data["period_type"] == "MONTHLY"
    assert data["alert_percentage"] == 80
    assert data["period"]["index"] == 3
    assert data["period"]["start_date"] == "2025-04-01"
    assert data["period"]["end_date"] == "2025-04-30"
    assert data["period"]["label"] == "Apr 2025"
    assert data["period"]["total_days"] == 30

    assert spent_by_line(data) == {
        ("Food", "Dining Out"): Decimal("3000"),  # 3500 - 500 refund
        ("Food", "Groceries"): Decimal("9600"),
        ("Household", None): Decimal("1500"),  # every Household sub category
    }

    dining, groceries, household = data["items"]
    assert dining["status"] == "WARNING"  # exactly 100%
    assert Decimal(dining["remaining_amount"]) == Decimal("0")
    assert groceries["status"] == "WARNING"  # 80%
    assert Decimal(groceries["percentage_used"]) == Decimal("80")
    assert groceries["remarks"] == "Monthly groceries"
    assert household["status"] == "ON_TRACK"
    assert Decimal(household["percentage_used"]) == Decimal("30")
    assert all(x["id"] for x in data["items"])

    assert Decimal(data["total_planned"]) == Decimal("20000")
    assert Decimal(data["total_spent"]) == Decimal("14100")
    assert Decimal(data["total_remaining"]) == Decimal("5900")
    assert Decimal(data["percentage_used"]) == Decimal("70.5")
    assert data["status"] == "ON_TRACK"
    # Food without sub category; Transfer excluded from reports
    assert Decimal(data["unbudgeted_spent"]) == Decimal("700")
    assert Decimal(data["actual_income"]) == Decimal("80000")
    assert Decimal(data["expected_income"]) == Decimal("80000")
    assert Decimal(data["planned_savings"]) == Decimal("60000")
    assert Decimal(data["actual_savings"]) == Decimal("65200")
    assert (data["on_track_count"], data["warning_count"], data["exceeded_count"]) == (1, 2, 0)


def test_report_of_period_without_transactions(client, budget_payload, april_transactions):
    created = create_budget(client, budget_payload)
    data = report(client, created["id"], "2025-06-10")

    assert data["period"]["label"] == "Jun 2025"
    assert Decimal(data["total_spent"]) == Decimal("0")
    assert data["status"] == "ON_TRACK"
    assert all(Decimal(x["spent_amount"]) == 0 for x in data["items"])


def test_report_counts_budget_line_of_category_excluded_from_reports(client, budget_payload, april_transactions, transfer):
    created = create_budget(
        client, budget_payload, items=[{"category_id": transfer, "amount": "10000"}]
    )
    data = report(client, created["id"], "2025-04-15")

    assert spent_by_line(data) == {("Transfer", None): Decimal("20000")}
    assert data["items"][0]["status"] == "EXCEEDED"
    assert Decimal(data["items"][0]["remaining_amount"]) == Decimal("-10000")
    assert data["status"] == "EXCEEDED"


def test_report_uses_split_parts(client, budget_payload, seed):
    """A transaction split across categories counts each part in its own line."""
    created = create_budget(client, budget_payload)
    response = client.post(
        "/transactions",
        json={
            "txn_date": "2025-04-05",
            "description": "Supermarket",
            "amount": -5000,
            "type_id": seed["expense_type_id"],
            "account_id": seed["bank_account_id"],
            "splits": [
                {"amount": -3000, "category_id": seed["food_id"], "subcategory_id": seed["groceries_id"]},
                {"amount": -2000, "category_id": seed["household_id"], "subcategory_id": seed["cleaning_id"]},
            ],
        },
    )
    assert response.status_code == 200, response.text

    data = report(client, created["id"], "2025-04-05")
    assert spent_by_line(data) == {
        ("Food", "Dining Out"): Decimal("0"),
        ("Food", "Groceries"): Decimal("3000"),
        ("Household", None): Decimal("2000"),
    }


def test_report_reflects_edited_and_deleted_transactions(client, budget_payload, seed, db_session):
    created = create_budget(client, budget_payload)
    txn = add_txn(db_session, "2025-04-05", -1000, seed["food_id"], seed["groceries_id"])
    assert spent_by_line(report(client, created["id"], "2025-04-05"))[("Food", "Groceries")] == Decimal("1000")

    # re-categorised -> moves to the other line
    txn.subcategory_id = seed["dining_id"]
    db_session.commit()
    lines = spent_by_line(report(client, created["id"], "2025-04-05"))
    assert lines[("Food", "Groceries")] == Decimal("0")
    assert lines[("Food", "Dining Out")] == Decimal("1000")

    db_session.delete(txn)
    db_session.commit()
    assert Decimal(report(client, created["id"], "2025-04-05")["total_spent"]) == Decimal("0")


def test_report_of_quarterly_budget(client, budget_payload, april_transactions):
    created = create_budget(client, budget_payload, period_type="QUARTERLY")
    data = report(client, created["id"], "2025-05-20")

    assert data["period"]["label"] == "Apr 2025 - Jun 2025"
    assert data["period"]["total_days"] == 91
    # whole quarter - 1 May groceries included, 31 Mar not
    assert spent_by_line(data)[("Food", "Groceries")] == Decimal("10599")


def test_report_of_salary_cycle_budget(client, budget_payload, seed, db_session):
    created = create_budget(client, budget_payload, start_date="2025-01-25")
    add_txn(db_session, "2025-03-24", -100, seed["household_id"])  # Feb cycle
    add_txn(db_session, "2025-03-25", -200, seed["household_id"])  # Mar cycle
    add_txn(db_session, "2025-04-24", -300, seed["household_id"])  # Mar cycle

    data = report(client, created["id"], "2025-04-01")
    assert data["period"]["start_date"] == "2025-03-25"
    assert data["period"]["end_date"] == "2025-04-24"
    assert data["period"]["label"] == "25 Mar 2025 - 24 Apr 2025"
    assert spent_by_line(data)[("Household", None)] == Decimal("500")


# -----------------------------
# Report - period selection / navigation
# -----------------------------
def test_navigation_flags(client, budget_payload):
    created = create_budget(client, budget_payload, end_date="2025-03-15")

    first = report(client, created["id"], "2025-01-10")
    assert (first["has_previous"], first["has_next"]) == (False, True)

    middle = report(client, created["id"], "2025-02-10")
    assert (middle["has_previous"], middle["has_next"]) == (True, True)

    last = report(client, created["id"], "2025-03-15")
    assert (last["has_previous"], last["has_next"]) == (True, False)
    # last period is cut off at the end date
    assert last["period"]["end_date"] == "2025-03-15"
    assert last["period"]["total_days"] == 15


def test_open_ended_budget_always_has_next(client, budget_payload):
    created = create_budget(client, budget_payload)
    assert report(client, created["id"], "2030-01-01")["has_next"] is True


def test_as_of_outside_budget_is_rejected(client, budget_payload):
    created = create_budget(client, budget_payload, end_date="2025-06-30")

    response = client.get(f"{API}/{created['id']}/report", params={"as_of": "2024-12-31"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Date is before the budget start date."

    response = client.get(f"{API}/{created['id']}/report", params={"as_of": "2025-07-01"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Date is after the budget end date."


def test_default_period_is_current_or_clamped(client, budget_payload, db_session):
    created = create_budget(client, budget_payload, end_date="2025-06-30")
    budget = get_budget(db_session, created["id"])

    def period_of(today):
        return BudgetReportService.get_report(db_session, budget, today=date.fromisoformat(today))["period"]

    # current period
    assert period_of("2025-03-10")["label"] == "Mar 2025"
    assert period_of("2025-03-10")["is_current"] is True
    # not started yet -> first period
    assert period_of("2024-11-01")["label"] == "Jan 2025"
    # ended -> last period
    assert period_of("2026-01-01")["label"] == "Jun 2025"


def test_default_period_via_api_is_current_month(client, budget_payload):
    today = date.today()
    created = create_budget(client, budget_payload, start_date="2020-01-01")
    period = report(client, created["id"])["period"]

    assert period["is_current"] is True
    assert date.fromisoformat(period["start_date"]) <= today <= date.fromisoformat(period["end_date"])


def test_progress_and_projection_of_current_period(client, budget_payload, seed, db_session):
    created = create_budget(client, budget_payload)
    add_txn(db_session, "2025-04-05", -3000, seed["food_id"], seed["groceries_id"])
    budget = get_budget(db_session, created["id"])

    data = BudgetReportService.get_report(db_session, budget, today=date(2025, 4, 10))
    assert data["period"]["days_elapsed"] == 10
    assert data["period"]["days_remaining"] == 20
    assert data["period"]["is_current"] is True

    groceries = next(x for x in data["items"] if x["subcategory_name"] == "Groceries")
    # 3,000 in 10 of 30 days -> 9,000 by month end
    assert groceries["projected_spent"] == Decimal("9000.00")

    # a future period has not started
    future = BudgetReportService.get_report(db_session, budget, as_of=date(2025, 5, 1), today=date(2025, 4, 10))
    assert future["period"]["days_elapsed"] == 0
    assert all(x["projected_spent"] is None for x in future["items"])


def test_report_of_unknown_or_other_users_budget_returns_404(client, db_session):
    other = Budget(name="Theirs", start_date=date(2025, 1, 1), user_id=2)
    db_session.add(other)
    db_session.commit()

    assert client.get(f"{API}/{uuid.uuid4()}/report").status_code == 404
    assert client.get(f"{API}/{other.id}/report").status_code == 404
    assert client.get(f"{API}/{other.id}/history").status_code == 404


# -----------------------------
# Current period (list / get)
# -----------------------------
def test_current_period_summary(client, budget_payload, april_transactions, db_session):
    created = create_budget(client, budget_payload)
    budget = get_budget(db_session, created["id"])

    data = BudgetService.map_budget(db_session, budget, today=date(2025, 4, 30))
    current = data["current_period"]
    assert current["period"]["label"] == "Apr 2025"
    assert current["period"]["days_remaining"] == 0
    assert current["total_spent"] == Decimal("14100.00")
    assert current["warning_count"] == 2
    # totals only - the item breakdown comes from /report
    assert "items" not in current

    listed = BudgetService.get_all(db_session, 1, today=date(2025, 4, 30))
    assert listed[0]["current_period"]["total_spent"] == Decimal("14100.00")


# -----------------------------
# History
# -----------------------------
def test_history_returns_last_periods_oldest_first(client, budget_payload, seed, db_session):
    created = create_budget(client, budget_payload)
    add_txn(db_session, "2025-02-10", -1000, seed["household_id"])
    add_txn(db_session, "2025-03-10", -6000, seed["household_id"])
    add_txn(db_session, "2025-04-10", -2000, seed["household_id"])

    response = client.get(f"{API}/{created['id']}/history", params={"count": 3, "as_of": "2025-04-15"})
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["budget_id"] == created["id"]
    assert data["period_type"] == "MONTHLY"
    assert [x["period"]["label"] for x in data["periods"]] == ["Feb 2025", "Mar 2025", "Apr 2025"]
    assert [Decimal(x["total_spent"]) for x in data["periods"]] == [
        Decimal("1000"), Decimal("6000"), Decimal("2000")
    ]
    assert [x["period"]["index"] for x in data["periods"]] == [1, 2, 3]
    assert all(Decimal(x["total_planned"]) == Decimal("20000") for x in data["periods"])


def test_history_does_not_go_before_first_period(client, budget_payload):
    created = create_budget(client, budget_payload)
    data = client.get(f"{API}/{created['id']}/history", params={"count": 12, "as_of": "2025-02-15"}).json()
    assert [x["period"]["label"] for x in data["periods"]] == ["Jan 2025", "Feb 2025"]


def test_history_of_ended_budget_ends_at_last_period(client, budget_payload, db_session):
    created = create_budget(client, budget_payload, end_date="2025-03-31")
    budget = get_budget(db_session, created["id"])

    data = BudgetReportService.get_history(db_session, budget, 6, today=date(2026, 1, 1))
    assert [x["period"]["label"] for x in data["periods"]] == ["Jan 2025", "Feb 2025", "Mar 2025"]


def test_history_count_is_validated(client, budget_payload):
    created = create_budget(client, budget_payload)
    for count in (0, 25):
        response = client.get(f"{API}/{created['id']}/history", params={"count": count})
        assert response.status_code == 422


# -----------------------------
# Suggestions
# -----------------------------
@pytest.fixture()
def past_spending(seed, db_session, transfer):
    s = seed
    # Jan - Mar 2025 (3 complete months before April)
    add_txn(db_session, "2025-01-10", -3000, s["food_id"], s["groceries_id"])
    add_txn(db_session, "2025-02-10", -3000, s["food_id"], s["groceries_id"])
    add_txn(db_session, "2025-03-10", -3000, s["food_id"], s["groceries_id"])
    add_txn(db_session, "2025-03-12", -1500, s["food_id"], s["dining_id"])
    add_txn(db_session, "2025-03-13", 300, s["food_id"], s["dining_id"])  # refund
    add_txn(db_session, "2025-02-20", -600, s["household_id"])
    add_txn(db_session, "2025-01-01", 80000, s["salary_id"])  # income - never suggested
    add_txn(db_session, "2025-01-05", -50000, transfer)  # excluded from reports
    # outside the window / other user
    add_txn(db_session, "2024-12-31", -99999, s["household_id"])
    add_txn(db_session, "2025-04-01", -99999, s["household_id"])
    add_txn(db_session, "2025-02-01", -99999, s["household_id"], user_id=2, account_id=None)


def test_suggestions_average_past_spending(client, past_spending):
    response = client.get(f"{API}/suggestions", params={"months": 3, "as_of": "2025-04-15"})
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["start_date"] == "2025-01-01"
    assert data["end_date"] == "2025-03-31"
    assert data["months"] == 3
    assert data["period_type"] == "MONTHLY"

    # biggest spending first; Salary (income) and Transfer are not suggested
    assert [x["category_name"] for x in data["categories"]] == ["Food", "Household"]

    food, household = data["categories"]
    assert Decimal(food["total_spent"]) == Decimal("10200")  # 9000 + 1500 - 300
    assert Decimal(food["suggested_amount"]) == Decimal("3400")
    assert [
        (x["subcategory_name"], Decimal(x["total_spent"]), Decimal(x["suggested_amount"]))
        for x in food["subcategories"]
    ] == [
        ("Groceries", Decimal("9000"), Decimal("3000")),
        ("Dining Out", Decimal("1200"), Decimal("400")),
    ]

    assert Decimal(household["suggested_amount"]) == Decimal("200")
    # spending without sub category is listed with an empty sub category
    assert household["subcategories"] == [
        {"subcategory_id": None, "subcategory_name": None, "total_spent": "600.00", "suggested_amount": "200.00"}
    ]


def test_suggestions_scale_to_period_type(client, past_spending):
    def food_suggestion(period_type):
        data = client.get(
            f"{API}/suggestions",
            params={"months": 3, "as_of": "2025-04-15", "period_type": period_type},
        ).json()
        return Decimal(data["categories"][0]["suggested_amount"])

    assert food_suggestion("MONTHLY") == Decimal("3400")
    assert food_suggestion("QUARTERLY") == Decimal("10200")
    assert food_suggestion("HALF_YEARLY") == Decimal("20400")
    assert food_suggestion("YEARLY") == Decimal("40800")


def test_suggestions_without_history_are_empty(client, seed):
    data = client.get(f"{API}/suggestions", params={"as_of": "2025-04-15"}).json()
    assert data["months"] == 3
    assert data["categories"] == []


def test_suggestions_validation(client, seed):
    assert client.get(f"{API}/suggestions", params={"months": 0}).status_code == 422
    assert client.get(f"{API}/suggestions", params={"months": 25}).status_code == 422

    response = client.get(f"{API}/suggestions", params={"period_type": "WEEKLY"})
    assert response.status_code == 400
    assert "period_type must be one of" in response.json()["detail"]


def test_suggestions_for_last_financial_year(client, seed, db_session):
    """
    The app asks for the last financial year (April - March) as the 12
    complete months before the current financial year started.
    """
    s = seed
    add_txn(db_session, "2025-03-31", -99999, s["household_id"])  # FY 2024-25 - excluded
    add_txn(db_session, "2025-04-01", -6000, s["household_id"])  # first day of FY 2025-26
    add_txn(db_session, "2025-10-15", -3000, s["household_id"])
    add_txn(db_session, "2026-03-31", -3000, s["household_id"])  # last day of FY 2025-26
    add_txn(db_session, "2026-04-01", -99999, s["household_id"])  # FY 2026-27 - excluded

    def suggest(period_type):
        response = client.get(
            f"{API}/suggestions",
            params={"months": 12, "as_of": "2026-04-01", "period_type": period_type},
        )
        assert response.status_code == 200, response.text
        return response.json()

    data = suggest("MONTHLY")
    assert (data["start_date"], data["end_date"]) == ("2025-04-01", "2026-03-31")
    household = data["categories"][0]
    assert Decimal(household["total_spent"]) == Decimal("12000")
    assert Decimal(household["suggested_amount"]) == Decimal("1000")  # per month

    assert Decimal(suggest("QUARTERLY")["categories"][0]["suggested_amount"]) == Decimal("3000")
    assert Decimal(suggest("YEARLY")["categories"][0]["suggested_amount"]) == Decimal("12000")
