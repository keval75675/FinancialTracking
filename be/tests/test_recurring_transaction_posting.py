import asyncio
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.jobs import recurring_transaction_job
from app.models.models import Account, Transaction
from app.models.recurring_transaction import RecurringTransaction
from app.schemas.recurring_transaction import RecurringTransactionStatusUpdate
from app.services import recurring_transaction_posting_service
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


def run(db_session, today, user_id=None):
    result = RecurringTransactionPostingService.process_due(
        db_session,
        today=today,
        user_id=user_id,
    )
    db_session.expire_all()
    return result


def get_item(db_session, recurring_id):
    db_session.expire_all()
    return db_session.get(RecurringTransaction, uuid.UUID(str(recurring_id)))


def posted(db_session, recurring_id=None):
    db_session.expire_all()
    query = db_session.query(Transaction)
    if recurring_id:
        query = query.filter(
            Transaction.recurring_transaction_id == uuid.UUID(str(recurring_id))
        )
    return query.order_by(Transaction.txn_date, Transaction.id).all()


def balance(db_session, account_id):
    db_session.expire_all()
    return Decimal(str(db_session.get(Account, account_id).current_balance))


def add_other_user_recurring(db_session, seed, **overrides):
    """Recurring transaction of user 2 (with their own account)."""
    if not db_session.get(Account, 60):
        db_session.add(Account(id=60, name="Other bank", user_id=2, current_balance=0))
    values = {
        "name": "Other user rent",
        "amount": Decimal("-100"),
        "type_id": seed["expense_type_id"],
        "category_id": seed["household_id"],
        "account_id": 60,
        "frequency": "MONTHLY",
        "interval_count": 1,
        "start_date": date(2025, 1, 5),
        "next_run_date": date(2025, 1, 5),
        "status": "ACTIVE",
        "occurrences_count": 0,
        "user_id": 2,
        **overrides,
    }
    item = RecurringTransaction(**values)
    db_session.add(item)
    db_session.commit()
    return item


# -----------------------------
# Posting
# -----------------------------
def test_posts_every_due_occurrence_up_to_today(client, recurring_payload, db_session, seed):
    created = create_recurring(client, recurring_payload)

    result = run(db_session, date(2025, 3, 10))

    rows = posted(db_session)
    assert [r.txn_date for r in rows] == [date(2025, 1, 5), date(2025, 2, 5), date(2025, 3, 5)]
    for row in rows:
        assert Decimal(str(row.amount)) == Decimal("-15000")
        assert row.description == "Rent - Flat 101"
        assert row.type_id == seed["expense_type_id"]
        assert row.category_id == seed["household_id"]
        assert row.subcategory_id == seed["cleaning_id"]
        assert row.account_id == seed["bank_account_id"]
        assert row.user_id == 1
        assert str(row.recurring_transaction_id) == created["id"]
        assert row.recurring_occurrence_date == row.txn_date
        assert row.split_group_id is None

    # balance moves exactly like 3 manual entries
    assert balance(db_session, seed["bank_account_id"]) == Decimal("10000") - Decimal("45000")

    item = get_item(db_session, created["id"])
    assert item.last_run_date == date(2025, 3, 5)
    assert item.occurrences_count == 3
    assert item.next_run_date == date(2025, 4, 5)
    assert item.status == "ACTIVE"

    assert result["run_date"] == date(2025, 3, 10)
    assert result["recurring_processed"] == 1
    assert result["transactions_created"] == 3
    assert result["completed_count"] == 0
    assert result["failed_count"] == 0
    [item_result] = result["items"]
    assert item_result["name"] == "House Rent"
    assert item_result["posted_dates"] == [date(2025, 1, 5), date(2025, 2, 5), date(2025, 3, 5)]
    assert item_result["amount_posted"] == Decimal("-45000")
    assert item_result["next_run_date"] == date(2025, 4, 5)


def test_today_is_inclusive_and_future_dates_are_not_posted(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload)

    result = run(db_session, date(2025, 1, 4))
    assert result["transactions_created"] == 0
    assert result["items"] == []
    assert posted(db_session) == []

    run(db_session, date(2025, 1, 5))
    assert [r.txn_date for r in posted(db_session)] == [date(2025, 1, 5)]


def test_running_again_never_posts_twice(client, recurring_payload, db_session, seed):
    create_recurring(client, recurring_payload)

    run(db_session, date(2025, 3, 10))
    second = run(db_session, date(2025, 3, 10))

    assert second["transactions_created"] == 0
    assert len(posted(db_session)) == 3
    assert balance(db_session, seed["bank_account_id"]) == Decimal("-35000")


def test_runs_continue_from_last_posted_occurrence(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload)

    run(db_session, date(2025, 2, 10))
    assert len(posted(db_session)) == 2

    result = run(db_session, date(2025, 3, 10))
    assert result["items"][0]["posted_dates"] == [date(2025, 3, 5)]
    assert len(posted(db_session)) == 3


def test_description_defaults_to_name(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload, description=None)
    run(db_session, date(2025, 1, 5))
    assert posted(db_session)[0].description == "House Rent"


def test_income_is_posted_as_positive_amount(client, recurring_payload, db_session, seed):
    create_recurring(
        client,
        recurring_payload,
        name="Salary",
        amount="85000.50",
        type_id=seed["income_type_id"],
        category_id=seed["salary_id"],
        subcategory_id=None,
        day_of_month=1,
        start_date="2025-02-01",
    )
    run(db_session, date(2025, 3, 1))

    rows = posted(db_session)
    assert [Decimal(str(r.amount)) for r in rows] == [Decimal("85000.50")] * 2
    assert all(r.subcategory_id is None for r in rows)
    assert balance(db_session, seed["bank_account_id"]) == Decimal("10000") + Decimal("170001.00")


def test_weekly_schedule_posts_each_week(client, recurring_payload, db_session):
    # every 2 weeks on Friday, from Wed 1 Jan 2025
    create_recurring(
        client, recurring_payload, frequency="WEEKLY", interval_count=2, day_of_week=4
    )
    run(db_session, date(2025, 2, 1))
    assert [r.txn_date for r in posted(db_session)] == [
        date(2025, 1, 3), date(2025, 1, 17), date(2025, 1, 31)
    ]


# -----------------------------
# Completion
# -----------------------------
def test_max_occurrences_completes_the_schedule(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload, max_occurrences=2)

    result = run(db_session, date(2025, 6, 1))

    assert [r.txn_date for r in posted(db_session)] == [date(2025, 1, 5), date(2025, 2, 5)]
    item = get_item(db_session, created["id"])
    assert item.status == "COMPLETED"
    assert item.next_run_date is None
    assert item.occurrences_count == 2
    assert result["completed_count"] == 1
    assert result["items"][0]["status"] == "COMPLETED"

    assert run(db_session, date(2026, 1, 1))["transactions_created"] == 0


def test_end_date_completes_the_schedule(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload, end_date="2025-03-31")

    run(db_session, date(2025, 12, 31))

    assert len(posted(db_session)) == 3
    assert get_item(db_session, created["id"]).status == "COMPLETED"


def test_completes_when_last_occurrence_is_posted_on_its_day(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload, end_date="2025-02-05")
    run(db_session, date(2025, 2, 5))
    assert get_item(db_session, created["id"]).status == "COMPLETED"


# -----------------------------
# Status / settings
# -----------------------------
def test_paused_schedule_is_not_posted(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    client.put(f"{API}/{created['id']}/status", json={"status": "PAUSED"})

    result = run(db_session, date(2025, 3, 10))

    assert result["transactions_created"] == 0
    assert posted(db_session) == []


def test_resume_skips_dates_missed_while_paused(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    run(db_session, date(2025, 1, 10))  # January posted
    client.put(f"{API}/{created['id']}/status", json={"status": "PAUSED"})

    # resumed on 10 Mar: Feb + Mar are skipped
    RecurringTransactionService.update_status(
        db_session,
        uuid.UUID(created["id"]),
        RecurringTransactionStatusUpdate(status="ACTIVE"),
        1,
        today=date(2025, 3, 10),
    )
    run(db_session, date(2025, 4, 10))

    assert [r.txn_date for r in posted(db_session)] == [date(2025, 1, 5), date(2025, 4, 5)]


def test_resume_without_skipping_posts_missed_dates(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    run(db_session, date(2025, 1, 10))
    client.put(f"{API}/{created['id']}/status", json={"status": "PAUSED"})

    RecurringTransactionService.update_status(
        db_session,
        uuid.UUID(created["id"]),
        RecurringTransactionStatusUpdate(status="ACTIVE", skip_missed=False),
        1,
        today=date(2025, 3, 10),
    )
    run(db_session, date(2025, 3, 10))

    assert [r.txn_date for r in posted(db_session)] == [
        date(2025, 1, 5), date(2025, 2, 5), date(2025, 3, 5)
    ]


def test_future_start_date_is_not_posted_early(client, recurring_payload, db_session):
    create_recurring(client, recurring_payload, start_date="2025-06-01")
    assert run(db_session, date(2025, 6, 4))["transactions_created"] == 0
    assert run(db_session, date(2025, 6, 5))["transactions_created"] == 1


def test_updated_amount_applies_to_future_postings_only(client, recurring_payload, db_session):
    created = create_recurring(client, recurring_payload)
    run(db_session, date(2025, 1, 10))

    client.put(f"{API}/{created['id']}", json={**recurring_payload, "amount": "-16000"})
    run(db_session, date(2025, 2, 10))

    assert [Decimal(str(r.amount)) for r in posted(db_session)] == [
        Decimal("-15000"), Decimal("-16000")
    ]


# -----------------------------
# Scope / limits / failures
# -----------------------------
def test_user_scope_and_all_users(client, recurring_payload, db_session, seed):
    create_recurring(client, recurring_payload)
    other = add_other_user_recurring(db_session, seed)

    result = run(db_session, date(2025, 1, 10), user_id=1)
    assert result["transactions_created"] == 1
    assert posted(db_session, other.id) == []

    # scheduler / cron: every user
    result = run(db_session, date(2025, 1, 10))
    assert result["transactions_created"] == 1
    [row] = posted(db_session, other.id)
    assert row.user_id == 2
    assert row.account_id == 60


def test_cap_per_run_continues_on_next_run(client, recurring_payload, db_session, monkeypatch):
    monkeypatch.setattr(recurring_transaction_posting_service, "MAX_POSTINGS_PER_RUN", 4)
    created = create_recurring(client, recurring_payload, frequency="DAILY")  # 1 Jan ..

    counts = [run(db_session, date(2025, 1, 10))["transactions_created"] for _ in range(4)]

    assert counts == [4, 4, 2, 0]
    assert [r.txn_date for r in posted(db_session)] == [
        date(2025, 1, d) for d in range(1, 11)
    ]
    assert get_item(db_session, created["id"]).next_run_date == date(2025, 1, 11)


def test_failing_item_is_reported_and_others_still_posted(client, recurring_payload, db_session, seed):
    db_session.add(Account(id=70, name="Closed account", user_id=1, current_balance=0))
    db_session.commit()
    broken = create_recurring(client, recurring_payload, name="Broken", account_id=70)
    good = create_recurring(client, recurring_payload)
    # account removed afterwards (SQLite does not enforce the foreign key)
    db_session.delete(db_session.get(Account, 70))
    db_session.commit()

    result = run(db_session, date(2025, 1, 10))

    assert result["failed_count"] == 1
    assert result["transactions_created"] == 1
    failed = next(x for x in result["items"] if x["name"] == "Broken")
    assert failed["error"] == "Account not found."
    assert posted(db_session, broken["id"]) == []
    assert len(posted(db_session, good["id"])) == 1
    assert get_item(db_session, broken["id"]).occurrences_count == 0


def test_unexpected_error_rolls_back_the_whole_item(client, recurring_payload, db_session, seed, monkeypatch):
    created = create_recurring(client, recurring_payload)

    def explode(*args, **kwargs):
        raise RuntimeError("db went away")

    monkeypatch.setattr(recurring_transaction_posting_service, "update_account_balance", explode)

    result = run(db_session, date(2025, 3, 10))

    assert result["failed_count"] == 1
    assert result["items"][0]["error"] == "Posting failed. Please try again later."
    assert posted(db_session) == []
    item = get_item(db_session, created["id"])
    assert item.occurrences_count == 0
    assert item.last_run_date is None
    assert item.next_run_date == date(2025, 1, 5)
    assert balance(db_session, seed["bank_account_id"]) == Decimal("10000")


def test_occurrence_cannot_be_posted_twice_at_database_level(client, recurring_payload, db_session, seed):
    created = create_recurring(client, recurring_payload)
    recurring_id = uuid.UUID(created["id"])

    def duplicate_row():
        return Transaction(
            txn_date=date(2025, 1, 5),
            description="dup",
            amount=-1,
            user_id=1,
            account_id=seed["bank_account_id"],
            recurring_transaction_id=recurring_id,
            recurring_occurrence_date=date(2025, 1, 5),
        )

    # e.g. another run already posted 5 Jan but this item was not moved on
    db_session.add(duplicate_row())
    db_session.commit()

    result = run(db_session, date(2025, 1, 10))
    assert result["items"][0]["error"] == "A transaction for this occurrence already exists."
    assert len(posted(db_session, recurring_id)) == 1

    db_session.add(duplicate_row())
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


# -----------------------------
# API
# -----------------------------
def test_process_endpoint_posts_for_current_user(client, recurring_payload, db_session, seed):
    today = date.today()
    created = create_recurring(
        client,
        recurring_payload,
        frequency="DAILY",
        start_date=(today - timedelta(days=2)).isoformat(),
    )
    other = add_other_user_recurring(db_session, seed, next_run_date=today, start_date=today)

    response = client.post(f"{API}/process")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["run_date"] == today.isoformat()
    assert body["transactions_created"] == 3
    assert body["recurring_processed"] == 1
    assert body["items"][0]["recurring_transaction_id"] == created["id"]
    assert body["items"][0]["posted_dates"] == [
        (today - timedelta(days=n)).isoformat() for n in (2, 1, 0)
    ]
    assert Decimal(body["items"][0]["amount_posted"]) == Decimal("-45000")
    assert body["items"][0]["next_run_date"] == (today + timedelta(days=1)).isoformat()
    assert posted(db_session, other.id) == []

    # the recurring transaction reflects the run
    data = client.get(f"{API}/{created['id']}").json()
    assert data["occurrences_count"] == 3
    assert data["last_run_date"] == today.isoformat()

    assert client.post(f"{API}/process").json()["transactions_created"] == 0


def test_transactions_list_shows_and_filters_recurring(client, recurring_payload, db_session, seed):
    created = create_recurring(client, recurring_payload)
    run(db_session, date(2025, 2, 10))
    client.post(
        "/transactions",
        json={
            "txn_date": "2025-01-20",
            "description": "Manual",
            "amount": -50,
            "type_id": seed["expense_type_id"],
            "category_id": seed["food_id"],
            "account_id": seed["bank_account_id"],
        },
    )

    items = client.get("/transactions", params={"sort_order": "asc"}).json()["items"]
    assert [i["description"] for i in items] == ["Rent - Flat 101", "Manual", "Rent - Flat 101"]
    assert items[0]["recurring_transaction_id"] == created["id"]
    assert items[0]["recurring_occurrence_date"] == "2025-01-05"
    assert items[0]["recurring_transaction_name"] == "House Rent"
    assert items[1]["recurring_transaction_id"] is None
    assert items[1]["recurring_transaction_name"] is None

    response = client.get("/transactions", params={"recurring_transaction_id": created["id"]})
    body = response.json()
    assert body["total"] == 2
    assert {i["recurring_occurrence_date"] for i in body["items"]} == {"2025-01-05", "2025-02-05"}


def test_deleting_recurring_keeps_posted_transactions(client, recurring_payload, db_session, seed):
    created = create_recurring(client, recurring_payload)
    run(db_session, date(2025, 2, 10))

    assert client.delete(f"{API}/{created['id']}").status_code == 200

    rows = posted(db_session)
    assert len(rows) == 2
    assert all(r.recurring_transaction_id is None for r in rows)
    assert all(r.recurring_occurrence_date is None for r in rows)
    assert balance(db_session, seed["bank_account_id"]) == Decimal("-20000")
    items = client.get("/transactions").json()["items"]
    assert all(i["recurring_transaction_name"] is None for i in items)


def test_deleted_posted_transaction_is_not_posted_again(client, recurring_payload, db_session, seed):
    create_recurring(client, recurring_payload)
    run(db_session, date(2025, 1, 10))
    [row] = posted(db_session)

    client.delete(f"/transactions/{row.id}")
    run(db_session, date(2025, 1, 10))

    assert posted(db_session) == []
    assert balance(db_session, seed["bank_account_id"]) == Decimal("10000")


def test_split_posted_transaction_keeps_link_on_first_part(client, recurring_payload, db_session, seed):
    created = create_recurring(client, recurring_payload)
    run(db_session, date(2025, 1, 10))
    [row] = posted(db_session)

    response = client.post(
        f"/transactions/{row.id}/split",
        json={
            "splits": [
                {"amount": -10000, "category_id": seed["household_id"]},
                {"amount": -5000, "category_id": seed["food_id"]},
            ]
        },
    )
    assert response.status_code == 200, response.text

    rows = posted(db_session)
    assert len(rows) == 2
    linked = [r for r in rows if r.recurring_transaction_id]
    assert [r.id for r in linked] == [row.id]
    assert str(linked[0].recurring_transaction_id) == created["id"]
    # the split does not confuse the schedule
    assert run(db_session, date(2025, 1, 10))["transactions_created"] == 0


# -----------------------------
# Background job
# -----------------------------
def test_job_run_posts_for_all_users(client, recurring_payload, db_session, seed, engine, monkeypatch):
    monkeypatch.setattr(
        recurring_transaction_job, "SessionLocal", sessionmaker(bind=engine)
    )
    create_recurring(client, recurring_payload)
    add_other_user_recurring(db_session, seed)

    result = recurring_transaction_job.run_recurring_transactions(today=date(2025, 1, 10))

    assert result["transactions_created"] == 2
    assert {r.user_id for r in posted(db_session)} == {1, 2}


def test_scheduler_keeps_running_after_errors(monkeypatch):
    calls = []

    def fake_run():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database down")

    monkeypatch.setattr(recurring_transaction_job, "run_recurring_transactions", fake_run)

    async def scenario():
        task = asyncio.create_task(
            recurring_transaction_job.recurring_transaction_scheduler(0)
        )
        while len(calls) < 3:
            await asyncio.sleep(0.01)
        await recurring_transaction_job.stop_recurring_scheduler(task)
        return task

    task = asyncio.run(scenario())
    assert len(calls) >= 3
    assert task.cancelled()


@pytest.mark.parametrize(
    "value, enabled",
    [(None, True), ("true", True), ("1", True), ("false", False), ("0", False), ("OFF", False)],
)
def test_scheduler_enabled_setting(monkeypatch, value, enabled):
    if value is None:
        monkeypatch.delenv("RECURRING_SCHEDULER_ENABLED", raising=False)
    else:
        monkeypatch.setenv("RECURRING_SCHEDULER_ENABLED", value)
    assert recurring_transaction_job.is_scheduler_enabled() is enabled


@pytest.mark.parametrize(
    "value, seconds",
    [(None, 3600), ("15", 900), ("0.5", 60), ("abc", 3600)],
)
def test_scheduler_interval_setting(monkeypatch, value, seconds):
    if value is None:
        monkeypatch.delenv("RECURRING_SCHEDULER_INTERVAL_MINUTES", raising=False)
    else:
        monkeypatch.setenv("RECURRING_SCHEDULER_INTERVAL_MINUTES", value)
    assert recurring_transaction_job.get_interval_seconds() == seconds


def test_disabled_scheduler_is_not_started(monkeypatch):
    monkeypatch.setenv("RECURRING_SCHEDULER_ENABLED", "false")

    async def scenario():
        task = recurring_transaction_job.start_recurring_scheduler()
        await recurring_transaction_job.stop_recurring_scheduler(task)
        return task

    assert asyncio.run(scenario()) is None
