import uuid
from datetime import date, timedelta
from decimal import Decimal

from app.models.models import Account, Category
from app.models.recurring_transaction import RecurringTransaction

API = "/recurring-transactions"


def create_recurring(client, payload, **overrides):
    body = {**payload, **overrides}
    response = client.post(API, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def set_run_state(db_session, recurring_id, **values):
    """Simulates the scheduler having posted occurrences."""
    item = db_session.get(RecurringTransaction, uuid.UUID(recurring_id))
    for key, value in values.items():
        setattr(item, key, value)
    db_session.commit()


# -----------------------------
# Create
# -----------------------------
def test_create_returns_schedule_and_joined_names(client, recurring_payload):
    data = create_recurring(client, recurring_payload)

    assert data["id"]
    assert data["status"] == "ACTIVE"
    assert data["name"] == "House Rent"
    assert Decimal(data["amount"]) == Decimal("-15000.00")
    # starts 1 Jan, due on the 5th
    assert data["next_run_date"] == "2025-01-05"
    assert data["last_run_date"] is None
    assert data["occurrences_count"] == 0
    assert data["remaining_occurrences"] is None
    assert data["user_id"] == 1
    assert data["type_name"] == "Expense"
    assert data["category_name"] == "Household"
    assert data["subcategory_name"] == "Cleaning"
    assert data["account_name"] == "HDFC Savings"
    assert data["remarks"] == "Paid to landlord"


def test_create_income_keeps_positive_amount_and_rounds(client, recurring_payload, seed):
    data = create_recurring(
        client,
        recurring_payload,
        name="Salary",
        amount="85000.555",
        type_id=seed["income_type_id"],
        category_id=seed["salary_id"],
        subcategory_id=None,
        day_of_month=31,
    )
    assert Decimal(data["amount"]) == Decimal("85000.56")
    assert data["subcategory_id"] is None
    assert data["next_run_date"] == "2025-01-31"


def test_create_with_max_occurrences_reports_remaining(client, recurring_payload):
    data = create_recurring(client, recurring_payload, max_occurrences=12)
    assert data["max_occurrences"] == 12
    assert data["remaining_occurrences"] == 12


def test_create_weekly_clears_month_setting(client, recurring_payload):
    data = create_recurring(
        client,
        recurring_payload,
        frequency="WEEKLY",
        day_of_week=4,
        day_of_month=5,
    )
    assert data["day_of_week"] == 4
    assert data["day_of_month"] is None
    # Friday of the start week (1 Jan 2025 is a Wednesday)
    assert data["next_run_date"] == "2025-01-03"


def test_create_monthly_clears_week_setting(client, recurring_payload):
    data = create_recurring(client, recurring_payload, day_of_week=2)
    assert data["day_of_week"] is None


def test_client_cannot_set_run_state_on_create(client, recurring_payload):
    data = create_recurring(
        client,
        recurring_payload,
        status="PAUSED",
        next_run_date="2030-01-01",
        last_run_date="2029-01-01",
        occurrences_count=99,
    )
    assert data["status"] == "ACTIVE"
    assert data["next_run_date"] == "2025-01-05"
    assert data["last_run_date"] is None
    assert data["occurrences_count"] == 0


def test_text_fields_are_trimmed(client, recurring_payload):
    data = create_recurring(
        client, recurring_payload, name="  Rent  ", description="   ", remarks=" x "
    )
    assert data["name"] == "Rent"
    assert data["description"] is None
    assert data["remarks"] == "x"


# -----------------------------
# Create - validation (422)
# -----------------------------
def test_create_rejects_invalid_payloads(client, recurring_payload):
    invalid = [
        {"amount": "0"},
        {"amount": "0.001"},
        {"name": "   "},
        {"name": ""},
        {"frequency": "FORTNIGHTLY"},
        {"interval_count": 0},
        {"interval_count": 366},
        {"day_of_month": 0},
        {"day_of_month": 32},
        {"frequency": "WEEKLY", "day_of_week": 7},
        {"end_date": "2024-12-31"},
        {"max_occurrences": 0},
        {"start_date": None},
        {"account_id": None},
        {"category_id": None},
    ]
    for override in invalid:
        response = client.post(API, json={**recurring_payload, **override})
        assert response.status_code == 422, (override, response.text)


# -----------------------------
# Create - business rules (400)
# -----------------------------
def test_create_rejects_account_of_other_user(client, recurring_payload, db_session):
    db_session.add(Account(id=50, name="Not mine", user_id=2, current_balance=0))
    db_session.commit()

    response = client.post(API, json={**recurring_payload, "account_id": 50})
    assert response.status_code == 400
    assert response.json()["detail"] == "Account not found."


def test_create_rejects_unknown_type(client, recurring_payload):
    response = client.post(API, json={**recurring_payload, "type_id": 999})
    assert response.status_code == 400
    assert response.json()["detail"] == "Type not found."


def test_create_rejects_category_of_other_user(client, recurring_payload, seed, db_session):
    db_session.add(Category(id=50, name="Other", type_id=seed["expense_type_id"], user_id=2))
    db_session.commit()

    response = client.post(
        API, json={**recurring_payload, "category_id": 50, "subcategory_id": None}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Category not found."


def test_create_rejects_category_of_other_type(client, recurring_payload, seed):
    response = client.post(
        API,
        json={**recurring_payload, "category_id": seed["salary_id"], "subcategory_id": None},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Category does not belong to the selected type."


def test_create_rejects_subcategory_of_other_category(client, recurring_payload, seed):
    response = client.post(
        API, json={**recurring_payload, "subcategory_id": seed["groceries_id"]}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Sub category does not belong to the selected category."


def test_create_rejects_duplicate_name_case_insensitive(client, recurring_payload):
    create_recurring(client, recurring_payload)
    response = client.post(API, json={**recurring_payload, "name": "house rent"})
    assert response.status_code == 400
    assert "already exists" in response.json()["detail"]


def test_create_rejects_schedule_without_any_occurrence(client, recurring_payload):
    # starts 10 Jan, due on the 5th, ends 31 Jan -> never runs
    response = client.post(
        API,
        json={**recurring_payload, "start_date": "2025-01-10", "end_date": "2025-01-31"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "No occurrence falls between the start date and end date."


# -----------------------------
# Read
# -----------------------------
def test_get_by_id(client, recurring_payload):
    created = create_recurring(client, recurring_payload)

    response = client.get(f"{API}/{created['id']}")
    assert response.status_code == 200
    assert response.json() == created


def test_get_unknown_returns_404(client):
    response = client.get(f"{API}/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["detail"] == "Recurring transaction not found"


def test_user_only_sees_own_recurring_transactions(client, recurring_payload, db_session, seed):
    other = RecurringTransaction(
        name="Other user rent",
        amount=-1,
        type_id=seed["expense_type_id"],
        category_id=seed["household_id"],
        account_id=seed["bank_account_id"],
        frequency="MONTHLY",
        interval_count=1,
        start_date=date(2025, 1, 1),
        next_run_date=date(2025, 1, 1),
        status="ACTIVE",
        user_id=2,
    )
    db_session.add(other)
    db_session.commit()

    create_recurring(client, recurring_payload)

    names = [r["name"] for r in client.get(API).json()]
    assert names == ["House Rent"]
    assert client.get(f"{API}/{other.id}").status_code == 404
    assert client.put(f"{API}/{other.id}", json=recurring_payload).status_code == 404
    assert client.put(f"{API}/{other.id}/status", json={"status": "PAUSED"}).status_code == 404
    assert client.delete(f"{API}/{other.id}").status_code == 404


def test_list_filters(client, recurring_payload, seed):
    rent = create_recurring(client, recurring_payload)
    create_recurring(
        client,
        recurring_payload,
        name="Salary",
        description="Monthly salary credit",
        amount="50000",
        type_id=seed["income_type_id"],
        category_id=seed["salary_id"],
        subcategory_id=None,
    )
    create_recurring(
        client,
        recurring_payload,
        name="Milk",
        description="Milk delivery",
        amount="-60",
        frequency="DAILY",
        category_id=seed["food_id"],
        subcategory_id=seed["groceries_id"],
    )
    client.put(f"{API}/{rent['id']}/status", json={"status": "PAUSED"})

    def names(**params):
        response = client.get(API, params=params)
        assert response.status_code == 200, response.text
        return sorted(r["name"] for r in response.json())

    assert names() == ["House Rent", "Milk", "Salary"]
    assert names(status="PAUSED") == ["House Rent"]
    assert names(status="ACTIVE") == ["Milk", "Salary"]
    assert names(frequency="DAILY") == ["Milk"]
    assert names(type_id=seed["income_type_id"]) == ["Salary"]
    assert names(category_id=seed["food_id"]) == ["Milk"]
    assert names(account_id=seed["bank_account_id"]) == ["House Rent", "Milk", "Salary"]
    assert names(account_id=999) == []
    # search matches name and description
    assert names(search="rent") == ["House Rent"]
    assert names(search="credit") == ["Salary"]


def test_list_is_ordered_by_next_run_date_with_ended_last(client, recurring_payload, db_session):
    late = create_recurring(client, recurring_payload, name="Late", day_of_month=25)
    create_recurring(client, recurring_payload, name="Early", day_of_month=2)
    create_recurring(client, recurring_payload, name="Middle", day_of_month=10)
    set_run_state(db_session, late["id"], next_run_date=None, status="COMPLETED")

    rows = client.get(API).json()
    assert [r["name"] for r in rows] == ["Early", "Middle", "Late"]
    assert [r["next_run_date"] for r in rows] == ["2025-01-02", "2025-01-10", None]


# -----------------------------
# Update
# -----------------------------
def test_update_changes_fields_and_recalculates_next_run(client, recurring_payload, seed):
    created = create_recurring(client, recurring_payload)

    response = client.put(
        f"{API}/{created['id']}",
        json={
            **recurring_payload,
            "name": "Rent (new flat)",
            "amount": "-18000",
            "frequency": "QUARTERLY",
            "day_of_month": 20,
            "category_id": seed["food_id"],
            "subcategory_id": seed["dining_id"],
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["id"] == created["id"]
    assert data["name"] == "Rent (new flat)"
    assert Decimal(data["amount"]) == Decimal("-18000.00")
    assert data["frequency"] == "QUARTERLY"
    assert data["next_run_date"] == "2025-01-20"
    assert data["category_name"] == "Food"
    assert data["subcategory_name"] == "Dining Out"


def test_update_continues_after_last_posted_occurrence(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    # scheduler already posted Jan, Feb and Mar
    set_run_state(
        db_session,
        created["id"],
        last_run_date=date(2025, 3, 5),
        next_run_date=date(2025, 4, 5),
        occurrences_count=3,
    )

    # move the due day to the 1st: April 1st is the next one, March 1st
    # is not re-posted because March was already posted
    data = client.put(
        f"{API}/{created['id']}", json={**recurring_payload, "day_of_month": 1}
    ).json()
    assert data["next_run_date"] == "2025-04-01"
    assert data["last_run_date"] == "2025-03-05"
    assert data["occurrences_count"] == 3


def test_update_completes_and_reactivates_schedule(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    set_run_state(
        db_session,
        created["id"],
        last_run_date=date(2025, 3, 5),
        next_run_date=date(2025, 4, 5),
        occurrences_count=3,
    )

    # limit to 3 occurrences -> all posted -> completed
    data = client.put(
        f"{API}/{created['id']}", json={**recurring_payload, "max_occurrences": 3}
    ).json()
    assert data["status"] == "COMPLETED"
    assert data["next_run_date"] is None
    assert data["remaining_occurrences"] == 0

    # extend -> active again and continues after March
    data = client.put(
        f"{API}/{created['id']}", json={**recurring_payload, "max_occurrences": 6}
    ).json()
    assert data["status"] == "ACTIVE"
    assert data["next_run_date"] == "2025-04-05"
    assert data["remaining_occurrences"] == 3

    # end date before the next occurrence -> completed
    data = client.put(
        f"{API}/{created['id']}", json={**recurring_payload, "end_date": "2025-03-31"}
    ).json()
    assert data["status"] == "COMPLETED"
    assert data["next_run_date"] is None


def test_update_keeps_paused_status(client, recurring_payload):
    created = create_recurring(client, recurring_payload)
    client.put(f"{API}/{created['id']}/status", json={"status": "PAUSED"})

    data = client.put(
        f"{API}/{created['id']}", json={**recurring_payload, "amount": "-16000"}
    ).json()
    assert data["status"] == "PAUSED"


def test_update_allows_same_name_but_not_other_existing_name(client, recurring_payload):
    created = create_recurring(client, recurring_payload)
    create_recurring(client, recurring_payload, name="Internet")

    response = client.put(
        f"{API}/{created['id']}", json={**recurring_payload, "name": "HOUSE RENT"}
    )
    assert response.status_code == 200
    assert response.json()["name"] == "HOUSE RENT"

    response = client.put(
        f"{API}/{created['id']}", json={**recurring_payload, "name": "internet"}
    )
    assert response.status_code == 400


def test_update_validates_master_data(client, recurring_payload, seed):
    created = create_recurring(client, recurring_payload)
    response = client.put(
        f"{API}/{created['id']}",
        json={**recurring_payload, "subcategory_id": seed["groceries_id"]},
    )
    assert response.status_code == 400


def test_update_unknown_returns_404(client, recurring_payload):
    response = client.put(f"{API}/{uuid.uuid4()}", json=recurring_payload)
    assert response.status_code == 404


# -----------------------------
# Status (pause / resume)
# -----------------------------
def test_pause_and_resume_skipping_missed_dates(client, recurring_payload):
    today = date.today()
    created = create_recurring(
        client, recurring_payload, start_date=(today - timedelta(days=200)).isoformat()
    )
    old_next_run = created["next_run_date"]

    response = client.put(f"{API}/{created['id']}/status", json={"status": "PAUSED"})
    assert response.status_code == 200, response.text
    paused = response.json()
    assert paused["status"] == "PAUSED"
    assert paused["next_run_date"] == old_next_run

    # default: dates missed while paused are skipped
    resumed = client.put(f"{API}/{created['id']}/status", json={"status": "ACTIVE"}).json()
    assert resumed["status"] == "ACTIVE"
    # first "5th of the month" on / after today
    expected = date(today.year, today.month, 5)
    if expected < today:
        expected = (expected.replace(day=1) + timedelta(days=32)).replace(day=5)
    assert resumed["next_run_date"] == expected.isoformat()


def test_resume_without_skipping_keeps_missed_dates(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    set_run_state(
        db_session,
        created["id"],
        last_run_date=date(2025, 2, 5),
        occurrences_count=2,
    )
    client.put(f"{API}/{created['id']}/status", json={"status": "PAUSED"})

    resumed = client.put(
        f"{API}/{created['id']}/status",
        json={"status": "ACTIVE", "skip_missed": False},
    ).json()
    assert resumed["status"] == "ACTIVE"
    # continues right after the last posted occurrence
    assert resumed["next_run_date"] == "2025-03-05"


def test_resume_active_is_a_no_op(client, recurring_payload):
    created = create_recurring(client, recurring_payload)
    data = client.put(f"{API}/{created['id']}/status", json={"status": "ACTIVE"}).json()
    assert data["status"] == "ACTIVE"
    # past due date is NOT skipped for a schedule that was never paused
    assert data["next_run_date"] == "2025-01-05"


def test_completed_cannot_be_paused_or_resumed(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload, max_occurrences=2)
    set_run_state(
        db_session,
        created["id"],
        status="COMPLETED",
        next_run_date=None,
        last_run_date=date(2025, 2, 5),
        occurrences_count=2,
    )

    response = client.put(f"{API}/{created['id']}/status", json={"status": "PAUSED"})
    assert response.status_code == 400

    response = client.put(f"{API}/{created['id']}/status", json={"status": "ACTIVE"})
    assert response.status_code == 400
    assert "has ended" in response.json()["detail"]


def test_status_cannot_be_set_to_completed_or_unknown(client, recurring_payload):
    created = create_recurring(client, recurring_payload)
    for status in ["COMPLETED", "STOPPED"]:
        response = client.put(f"{API}/{created['id']}/status", json={"status": status})
        assert response.status_code == 422


# -----------------------------
# Delete
# -----------------------------
def test_delete(client, recurring_payload):
    created = create_recurring(client, recurring_payload)

    response = client.delete(f"{API}/{created['id']}")
    assert response.status_code == 200
    assert response.json()["message"] == "Recurring transaction deleted successfully"

    assert client.get(API).json() == []
    assert client.delete(f"{API}/{created['id']}").status_code == 404


def test_delete_does_not_touch_transactions_or_balance(client, recurring_payload, db_session, seed):
    created = create_recurring(client, recurring_payload)
    client.delete(f"{API}/{created['id']}")

    db_session.expire_all()
    account = db_session.get(Account, seed["bank_account_id"])
    assert Decimal(str(account.current_balance)) == Decimal("10000")


# -----------------------------
# Preview
# -----------------------------
def test_preview(client):
    response = client.post(
        f"{API}/preview",
        json={"frequency": "MONTHLY", "day_of_month": 31, "start_date": "2025-01-15", "count": 4},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "next_run_date": "2025-01-31",
        "dates": ["2025-01-31", "2025-02-28", "2025-03-31", "2025-04-30"],
    }


def test_preview_defaults_to_five_dates(client):
    data = client.post(
        f"{API}/preview", json={"frequency": "WEEKLY", "start_date": "2025-01-01"}
    ).json()
    assert len(data["dates"]) == 5


def test_preview_respects_end_date_and_max_occurrences(client):
    data = client.post(
        f"{API}/preview",
        json={"frequency": "DAILY", "start_date": "2025-01-01", "max_occurrences": 2, "count": 10},
    ).json()
    assert data["dates"] == ["2025-01-01", "2025-01-02"]

    data = client.post(
        f"{API}/preview",
        json={
            "frequency": "MONTHLY",
            "start_date": "2025-01-10",
            "day_of_month": 5,
            "end_date": "2025-01-31",
        },
    ).json()
    assert data == {"next_run_date": None, "dates": []}


def test_preview_continues_after_last_run_for_edits(client):
    # quarterly on the 15th, already posted up to 15 Apr
    data = client.post(
        f"{API}/preview",
        json={
            "frequency": "QUARTERLY",
            "start_date": "2025-01-15",
            "after": "2025-04-15",
            "count": 3,
        },
    ).json()
    assert data == {
        "next_run_date": "2025-07-15",
        "dates": ["2025-07-15", "2025-10-15", "2026-01-15"],
    }

    # 12 times in total, 11 already posted -> only one left
    data = client.post(
        f"{API}/preview",
        json={
            "frequency": "MONTHLY",
            "start_date": "2025-01-05",
            "after": "2025-11-05",
            "max_occurrences": 12,
            "occurrences_count": 11,
        },
    ).json()
    assert data["dates"] == ["2025-12-05"]

    # all posted -> nothing left
    data = client.post(
        f"{API}/preview",
        json={
            "frequency": "MONTHLY",
            "start_date": "2025-01-05",
            "max_occurrences": 12,
            "occurrences_count": 12,
        },
    ).json()
    assert data == {"next_run_date": None, "dates": []}


def test_preview_validation(client):
    for body in [
        {"frequency": "HOURLY", "start_date": "2025-01-01"},
        {"frequency": "DAILY", "start_date": "2025-01-01", "count": 0},
        {"frequency": "DAILY", "start_date": "2025-01-01", "count": 25},
        {"frequency": "DAILY", "start_date": "2025-01-02", "end_date": "2025-01-01"},
        {"frequency": "DAILY", "start_date": "2025-01-01", "occurrences_count": -1},
    ]:
        assert client.post(f"{API}/preview", json=body).status_code == 422, body


# -----------------------------
# Table
# -----------------------------
def test_run_state_columns_exist(db_session):
    from sqlalchemy import inspect

    columns = {
        c["name"]
        for c in inspect(db_session.get_bind()).get_columns("recurring_transactions")
    }
    assert {
        "frequency",
        "interval_count",
        "day_of_month",
        "day_of_week",
        "start_date",
        "end_date",
        "max_occurrences",
        "status",
        "next_run_date",
        "last_run_date",
        "occurrences_count",
    } <= columns
