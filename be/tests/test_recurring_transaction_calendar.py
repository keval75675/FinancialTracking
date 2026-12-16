import uuid
from datetime import date, timedelta
from decimal import Decimal

from app.models.models import Account
from app.models.recurring_transaction import RecurringTransaction
from app.schemas.recurring_transaction import RecurringTransactionStatusUpdate
from app.services.recurring_calendar_service import RecurringCalendarService
from app.services.recurring_transaction_posting_service import (
    RecurringTransactionPostingService,
)
from app.services.recurring_transaction_service import (
    RecurringTransactionService,
)

API = "/recurring-transactions"


# -----------------------------
# Helpers
# -----------------------------
def create_recurring(client, payload, **overrides):
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def post_due(db_session, today):
    RecurringTransactionPostingService.process_due(db_session, today=today)
    db_session.expire_all()


def calendar(db_session, start, end, today, user_id=1):
    db_session.expire_all()
    return RecurringCalendarService.get_calendar(
        db_session,
        user_id,
        date.fromisoformat(start),
        date.fromisoformat(end),
        today=date.fromisoformat(today),
    )["occurrences"]


def summary(occurrences):
    """[(date, name, status)] - easy to compare."""
    return [(x["date"].isoformat(), x["name"], x["status"]) for x in occurrences]


# -----------------------------
# Statuses
# -----------------------------
def test_posted_due_and_scheduled_occurrences(client, recurring_payload, db_session, seed):
    created = create_recurring(client, recurring_payload)  # monthly on the 5th from 1 Jan
    post_due(db_session, date(2025, 2, 10))  # Jan + Feb posted

    rows = calendar(db_session, "2025-01-01", "2025-04-30", today="2025-03-10")

    assert summary(rows) == [
        ("2025-01-05", "House Rent", "POSTED"),
        ("2025-02-05", "House Rent", "POSTED"),
        # passed, not posted yet - the next run posts it
        ("2025-03-05", "House Rent", "DUE"),
        ("2025-04-05", "House Rent", "SCHEDULED"),
    ]

    posted, _, due, scheduled = rows
    assert posted["transaction_id"] is not None
    assert posted["txn_date"] == date(2025, 1, 5)
    assert posted["amount"] == Decimal("-15000")
    assert str(posted["recurring_transaction_id"]) == created["id"]
    assert posted["category_name"] == "Household"
    assert posted["subcategory_name"] == "Cleaning"
    assert posted["account_name"] == "HDFC Savings"
    assert posted["frequency"] == "MONTHLY"

    for row in (due, scheduled):
        assert row["transaction_id"] is None
        assert row["txn_date"] is None
        assert row["amount"] == Decimal("-15000")
        assert row["category_name"] == "Household"


def test_only_dates_in_the_range(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload)
    post_due(db_session, date(2025, 2, 10))

    assert summary(calendar(db_session, "2025-02-01", "2025-02-28", today="2025-03-10")) == [
        ("2025-02-05", "House Rent", "POSTED"),
    ]
    assert summary(calendar(db_session, "2025-04-06", "2025-05-04", today="2025-03-10")) == []
    # single day range
    assert summary(calendar(db_session, "2025-04-05", "2025-04-05", today="2025-03-10")) == [
        ("2025-04-05", "House Rent", "SCHEDULED"),
    ]


def test_several_recurring_transactions_are_sorted_by_date_and_name(client, recurring_payload, db_session, seed):
    create_recurring(client, recurring_payload)
    create_recurring(
        client,
        recurring_payload,
        name="Salary",
        amount="50000",
        type_id=seed["income_type_id"],
        category_id=seed["salary_id"],
        subcategory_id=None,
        day_of_month=1,
    )
    create_recurring(
        client,
        recurring_payload,
        name="Internet",
        amount="-999",
        day_of_month=5,
    )

    rows = calendar(db_session, "2025-01-01", "2025-01-31", today="2024-12-01")
    assert summary(rows) == [
        ("2025-01-01", "Salary", "SCHEDULED"),
        ("2025-01-05", "House Rent", "SCHEDULED"),
        ("2025-01-05", "Internet", "SCHEDULED"),
    ]
    assert rows[0]["amount"] == Decimal("50000")


def test_weekly_and_daily_schedules(client, recurring_payload, db_session):
    create_recurring(
        client, recurring_payload, name="Fortnightly", frequency="WEEKLY", interval_count=2, day_of_week=4
    )
    create_recurring(client, recurring_payload, name="Milk", frequency="DAILY", start_date="2025-01-30")

    rows = calendar(db_session, "2025-01-01", "2025-02-02", today="2024-12-01")
    fortnightly = [x["date"].isoformat() for x in rows if x["name"] == "Fortnightly"]
    milk = [x["date"].isoformat() for x in rows if x["name"] == "Milk"]

    assert fortnightly == ["2025-01-03", "2025-01-17", "2025-01-31"]
    assert milk == ["2025-01-30", "2025-01-31", "2025-02-01", "2025-02-02"]


# -----------------------------
# Posted values
# -----------------------------
def test_posted_shows_the_transaction_as_edited(client, recurring_payload, db_session, seed):
    create_recurring(client, recurring_payload)
    post_due(db_session, date(2025, 1, 10))
    [posted] = calendar(db_session, "2025-01-01", "2025-01-31", today="2025-01-10")

    client.put(
        f"/transactions/{posted['transaction_id']}",
        json={
            "txn_date": "2025-01-07",
            "description": "Rent paid late",
            "amount": -16000,
            "type_id": seed["expense_type_id"],
            "category_id": seed["food_id"],
            "subcategory_id": None,
            "account_id": seed["bank_account_id"],
        },
    )

    [row] = calendar(db_session, "2025-01-01", "2025-01-31", today="2025-01-10")
    # stays on its schedule date, shows what was really booked
    assert row["date"] == date(2025, 1, 5)
    assert row["txn_date"] == date(2025, 1, 7)
    assert row["amount"] == Decimal("-16000")
    assert row["category_name"] == "Food"
    assert row["name"] == "House Rent"


def test_split_posted_transaction_shows_the_whole_amount(client, recurring_payload, db_session, seed):
    create_recurring(client, recurring_payload)
    post_due(db_session, date(2025, 1, 10))
    [posted] = calendar(db_session, "2025-01-01", "2025-01-31", today="2025-01-10")

    response = client.post(
        f"/transactions/{posted['transaction_id']}/split",
        json={
            "splits": [
                {"amount": -10000, "category_id": seed["household_id"]},
                {"amount": -5000, "category_id": seed["food_id"]},
            ]
        },
    )
    assert response.status_code == 200, response.text

    rows = calendar(db_session, "2025-01-01", "2025-01-31", today="2025-01-10")
    assert len(rows) == 1
    assert rows[0]["amount"] == Decimal("-15000")


# -----------------------------
# Schedule settings
# -----------------------------
def test_respects_remaining_occurrences(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload, max_occurrences=3)
    post_due(db_session, date(2025, 2, 10))  # 2 of 3 posted

    assert summary(calendar(db_session, "2025-01-01", "2025-12-31", today="2025-02-10")) == [
        ("2025-01-05", "House Rent", "POSTED"),
        ("2025-02-05", "House Rent", "POSTED"),
        ("2025-03-05", "House Rent", "SCHEDULED"),
    ]

    # remaining dates are counted from the next run, not from the range start
    assert summary(calendar(db_session, "2025-04-01", "2025-12-31", today="2025-02-10")) == []


def test_respects_end_date(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload, end_date="2025-03-31")
    dates = [x["date"].isoformat() for x in calendar(db_session, "2025-01-01", "2025-12-31", today="2024-12-01")]
    assert dates == ["2025-01-05", "2025-02-05", "2025-03-05"]


def test_completed_shows_only_what_was_posted(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload, max_occurrences=2)
    post_due(db_session, date(2025, 6, 1))
    assert db_session.get(RecurringTransaction, uuid.UUID(created["id"])).status == "COMPLETED"

    assert summary(calendar(db_session, "2025-01-01", "2025-12-31", today="2025-06-01")) == [
        ("2025-01-05", "House Rent", "POSTED"),
        ("2025-02-05", "House Rent", "POSTED"),
    ]


def test_paused_and_resumed_with_skipped_dates(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    post_due(db_session, date(2025, 1, 10))
    client.put(f"{API}/{created['id']}/status", json={"status": "PAUSED"})

    # paused: the dates it would post are shown as PAUSED
    assert summary(calendar(db_session, "2025-01-01", "2025-03-31", today="2025-03-10")) == [
        ("2025-01-05", "House Rent", "POSTED"),
        ("2025-02-05", "House Rent", "PAUSED"),
        ("2025-03-05", "House Rent", "PAUSED"),
    ]

    # resumed on 10 Mar skipping missed dates: Feb / Mar are not shown anymore
    RecurringTransactionService.update_status(
        db_session,
        uuid.UUID(created["id"]),
        RecurringTransactionStatusUpdate(status="ACTIVE"),
        1,
        today=date(2025, 3, 10),
    )
    assert summary(calendar(db_session, "2025-01-01", "2025-04-30", today="2025-03-10")) == [
        ("2025-01-05", "House Rent", "POSTED"),
        ("2025-04-05", "House Rent", "SCHEDULED"),
    ]


def test_future_start_date(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload, start_date="2025-06-10")
    assert summary(calendar(db_session, "2025-05-01", "2025-07-31", today="2025-05-01")) == [
        ("2025-07-05", "House Rent", "SCHEDULED"),
    ]


def test_long_running_daily_schedule_is_computed_for_the_range_only(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload, name="Milk", frequency="DAILY", start_date="2015-01-01")
    rows = calendar(db_session, "2025-02-01", "2025-02-28", today="2014-12-01")
    assert len(rows) == 28
    assert rows[0]["date"] == date(2025, 2, 1)


# -----------------------------
# Scope
# -----------------------------
def test_deleted_recurring_transaction_leaves_the_calendar(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    post_due(db_session, date(2025, 2, 10))
    client.delete(f"{API}/{created['id']}")

    assert calendar(db_session, "2025-01-01", "2025-12-31", today="2025-02-10") == []


def test_only_own_recurring_transactions(client, recurring_payload, db_session, seed):
    create_recurring(client, recurring_payload)
    db_session.add(Account(id=60, name="Other bank", user_id=2, current_balance=0))
    db_session.add(
        RecurringTransaction(
            name="Other user rent",
            amount=Decimal("-100"),
            type_id=seed["expense_type_id"],
            category_id=seed["household_id"],
            account_id=60,
            frequency="MONTHLY",
            interval_count=1,
            start_date=date(2025, 1, 5),
            next_run_date=date(2025, 1, 5),
            status="ACTIVE",
            occurrences_count=0,
            user_id=2,
        )
    )
    db_session.commit()
    post_due(db_session, date(2025, 1, 10))  # posts for both users

    names = {x["name"] for x in calendar(db_session, "2025-01-01", "2025-02-28", today="2025-01-10")}
    assert names == {"House Rent"}
    names = {x["name"] for x in calendar(db_session, "2025-01-01", "2025-02-28", today="2025-01-10", user_id=2)}
    assert names == {"Other user rent"}


# -----------------------------
# API
# -----------------------------
def test_calendar_endpoint(client, recurring_payload):
    today = date.today()
    create_recurring(
        client,
        recurring_payload,
        frequency="DAILY",
        day_of_month=None,
        start_date=(today - timedelta(days=1)).isoformat(),
    )
    client.post(f"{API}/process")  # yesterday + today posted

    start = today - timedelta(days=3)
    end = today + timedelta(days=2)
    response = client.get(f"{API}/calendar", params={"start_date": start.isoformat(), "end_date": end.isoformat()})
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["start_date"] == start.isoformat()
    assert body["end_date"] == end.isoformat()
    assert [(x["date"], x["status"]) for x in body["occurrences"]] == [
        ((today - timedelta(days=1)).isoformat(), "POSTED"),
        (today.isoformat(), "POSTED"),
        ((today + timedelta(days=1)).isoformat(), "SCHEDULED"),
        ((today + timedelta(days=2)).isoformat(), "SCHEDULED"),
    ]
    assert Decimal(body["occurrences"][0]["amount"]) == Decimal("-15000")


def test_calendar_route_is_not_taken_as_an_id(client, recurring_payload):
    created = create_recurring(client, recurring_payload)
    assert client.get(f"{API}/calendar", params={"start_date": "2025-01-01", "end_date": "2025-01-31"}).status_code == 200
    assert client.get(f"{API}/{created['id']}").status_code == 200


def test_calendar_range_validation(client):
    def get(**params):
        return client.get(f"{API}/calendar", params=params)

    response = get(start_date="2025-02-01", end_date="2025-01-31")
    assert response.status_code == 400
    assert response.json()["detail"] == "End date must be on or after start date."

    response = get(start_date="2025-01-01", end_date="2026-01-02")  # 367 days
    assert response.status_code == 400
    assert response.json()["detail"] == "Date range cannot be longer than 366 days."

    assert get(start_date="2024-01-01", end_date="2024-12-31").status_code == 200  # 366 days
    assert get(start_date="2025-01-01").status_code == 422
    assert get(start_date="not-a-date", end_date="2025-01-31").status_code == 422
