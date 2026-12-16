"""
EMI auto-pay: a loan's EMIs posted by the recurring transaction job.

The loan (conftest liability_payload): 10 lakh @ 8.5% for 20 years, EMI
8678.24, first EMI 5 Feb 2025. The bank account starts at 10000.
"""
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models.liability import Liability, LiabilityPayment
from app.models.models import Account, Transaction
from app.models.recurring_transaction import RecurringTransaction
from app.schemas.liability import LiabilityRecordDueRequest
from app.services.liability_payment_service import LiabilityPaymentService
from app.services.recurring_transaction_posting_service import RecurringTransactionPostingService

API = "/liabilities"
EMI = Decimal("8678.24")


# -----------------------------
# Helpers
# -----------------------------
@pytest.fixture()
def auto_pay_body(seed):
    return {
        "account_id": seed["bank_account_id"],
        "type_id": seed["expense_type_id"],
        "category_id": seed["household_id"],
        "subcategory_id": seed["cleaning_id"],
        "start_date": "2025-02-01",
    }


@pytest.fixture()
def loan(client, liability_payload):
    return client.post(API, json=liability_payload).json()


def turn_on(client, liability_id, body, **overrides):
    response = client.post(f"{API}/{liability_id}/auto-pay", json={**body, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def run(db_session, today, user_id=None):
    result = RecurringTransactionPostingService.process_due(db_session, today=today, user_id=user_id)
    db_session.expire_all()
    return result


def payments(client, liability_id):
    """[(date, amount, auto paid)]"""
    return [
        (x["payment_date"], Decimal(x["amount"]), x["is_auto_paid"])
        for x in client.get(f"{API}/{liability_id}/payments").json()
    ]


def liability(client, liability_id):
    return client.get(f"{API}/{liability_id}").json()


def balance(db_session, seed):
    db_session.expire_all()
    return Decimal(str(db_session.get(Account, seed["bank_account_id"]).current_balance))


def recurring(db_session):
    db_session.expire_all()
    return db_session.query(RecurringTransaction).one()


# -----------------------------
# Turn on
# -----------------------------
def test_turn_on_creates_a_monthly_recurring_transaction_on_the_emi_day(client, loan, auto_pay_body, seed):
    data = turn_on(client, loan["id"], auto_pay_body, description=" SBI EMI ", remarks="ECS mandate")

    auto_pay = data["auto_pay"]
    assert auto_pay["name"] == "EMI - SBI Home Loan"
    assert auto_pay["description"] == "SBI EMI"
    assert auto_pay["remarks"] == "ECS mandate"
    assert auto_pay["status"] == "ACTIVE"
    assert auto_pay["day_of_month"] == 5
    # never before the first EMI
    assert auto_pay["start_date"] == "2025-02-05"
    assert auto_pay["next_run_date"] == "2025-02-05"
    assert Decimal(auto_pay["next_amount"]) == EMI
    assert auto_pay["occurrences_count"] == 0
    assert (auto_pay["account_name"], auto_pay["type_name"], auto_pay["category_name"], auto_pay["subcategory_name"]) == (
        "HDFC Savings", "Expense", "Household", "Cleaning",
    )

    # it is a normal recurring transaction - linked to the loan
    [row] = client.get("/recurring-transactions").json()
    assert row["id"] == auto_pay["recurring_transaction_id"]
    assert row["liability_id"] == loan["id"]
    assert row["liability_name"] == "SBI Home Loan"
    assert (row["frequency"], row["interval_count"], row["day_of_month"]) == ("MONTHLY", 1, 5)
    assert Decimal(row["amount"]) == -EMI


def test_posting_starts_today_by_default_and_never_before_the_first_emi(client, loan, auto_pay_body):
    body = {k: v for k, v in auto_pay_body.items() if k != "start_date"}
    data = turn_on(client, loan["id"], body)
    today = date.today()
    assert data["auto_pay"]["start_date"] == today.isoformat()
    assert data["auto_pay"]["next_run_date"] >= today.isoformat()

    client.delete(f"{API}/{loan['id']}/auto-pay")
    data = turn_on(client, loan["id"], auto_pay_body, start_date="2024-06-01")
    assert data["auto_pay"]["start_date"] == "2025-02-05"


def test_next_run_skips_emis_already_paid(client, loan, auto_pay_body, db_session):
    LiabilityPaymentService.record_due(
        db_session, db_session.get(Liability, uuid.UUID(loan["id"])), LiabilityRecordDueRequest(up_to=date(2025, 3, 31)), 1, today=date(2025, 3, 31)
    )
    data = turn_on(client, loan["id"], auto_pay_body)
    # Feb / Mar are paid - the first EMI the auto-pay posts is April's
    assert data["auto_pay"]["next_run_date"] == "2025-04-05"


def test_turn_on_rules(client, loan, liability_payload, auto_pay_body, seed, db_session):
    def error(liability_id, **overrides):
        response = client.post(f"{API}/{liability_id}/auto-pay", json={**auto_pay_body, **overrides})
        assert response.status_code == 400, response.text
        return response.json()["detail"]

    # master data is checked like any recurring transaction
    assert error(loan["id"], account_id=999) == "Account not found."
    assert error(loan["id"], category_id=seed["salary_id"]) == "Category does not belong to the selected type."
    assert error(loan["id"], subcategory_id=seed["groceries_id"]) == "Sub category does not belong to the selected category."

    borrowed = client.post(API, json={"name": "Friend", "liability_type": "BORROWED", "principal_amount": "1000", "start_date": "2025-01-01"}).json()
    assert error(borrowed["id"]) == "Liability has no EMI schedule. Set the tenure or EMI amount."

    closed = client.post(API, json={**liability_payload, "name": "Closed"}).json()
    client.put(f"{API}/{closed['id']}/status", json={"status": "CLOSED", "closed_date": "2025-02-01"})
    assert error(closed["id"]) == "Liability is closed. Reopen it to turn on auto-pay."

    repaid = client.post(API, json={**liability_payload, "name": "Repaid", "principal_amount": "1000", "tenure_months": 1}).json()
    client.post(f"{API}/{repaid['id']}/payments", json={"payment_date": "2025-01-20", "payment_type": "PREPAYMENT", "amount": "1000"})
    assert error(repaid["id"]) == "Liability is fully repaid - there is nothing left to auto-pay."

    turn_on(client, loan["id"], auto_pay_body)
    assert error(loan["id"]) == "Auto-pay is already on for this liability."


def test_recurring_name_must_be_free(client, loan, auto_pay_body, recurring_payload):
    client.post("/recurring-transactions", json={**recurring_payload, "name": "EMI - SBI Home Loan"})
    response = client.post(f"{API}/{loan['id']}/auto-pay", json=auto_pay_body)
    assert response.status_code == 400
    assert response.json()["detail"] == "Recurring transaction EMI - SBI Home Loan already exists."


def test_not_found(client, loan, auto_pay_body, db_session):
    other = Liability(
        name="Other", liability_type="HOME_LOAN", principal_amount=Decimal("1000"), interest_rate=Decimal("9"),
        interest_type="REDUCING", start_date=date(2025, 1, 1), tenure_months=12, first_emi_date=date(2025, 2, 1),
        status="ACTIVE", user_id=2,
    )
    db_session.add(other)
    db_session.commit()

    assert client.post(f"{API}/{other.id}/auto-pay", json=auto_pay_body).status_code == 404
    assert client.put(f"{API}/{loan['id']}/auto-pay", json=auto_pay_body).status_code == 404
    assert client.delete(f"{API}/{loan['id']}/auto-pay").status_code == 404


# -----------------------------
# Posting by the recurring transaction job
# -----------------------------
def test_job_posts_the_emi_and_records_the_loan_payment(client, loan, auto_pay_body, db_session, seed):
    turn_on(client, loan["id"], auto_pay_body)

    result = run(db_session, date(2025, 3, 10))

    assert result["transactions_created"] == 2
    assert result["failed_count"] == 0
    assert result["items"][0]["amount_posted"] == -2 * EMI

    # the bank side: two debits, balance down by two EMIs
    posted = db_session.query(Transaction).order_by(Transaction.txn_date).all()
    assert [(t.txn_date, Decimal(str(t.amount))) for t in posted] == [(date(2025, 2, 5), -EMI), (date(2025, 3, 5), -EMI)]
    first = posted[0]
    assert (first.description, first.category_id, first.subcategory_id, first.account_id) == (
        "EMI - SBI Home Loan", seed["household_id"], seed["cleaning_id"], seed["bank_account_id"],
    )
    assert balance(db_session, seed) == Decimal("10000") - 2 * EMI

    # the loan side: the payments, each linked to its debit
    assert payments(client, loan["id"]) == [("2025-02-05", EMI, True), ("2025-03-05", EMI, True)]
    linked = client.get(f"{API}/{loan['id']}/payments").json()
    assert {p["transaction_id"] for p in linked} == {t.id for t in posted}
    assert linked[0]["account_name"] == "HDFC Savings"

    data = liability(client, loan["id"])
    assert data["emi_paid_count"] == 2
    assert data["next_due_date"] == "2025-04-05"
    assert data["auto_pay"]["next_run_date"] == "2025-04-05"
    assert data["auto_pay"]["occurrences_count"] == 2


def test_running_again_posts_nothing_twice(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    run(db_session, date(2025, 3, 10))
    assert run(db_session, date(2025, 3, 10))["transactions_created"] == 0
    assert len(payments(client, loan["id"])) == 2


def test_emis_due_before_the_start_are_not_posted(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body, start_date="2025-03-01")
    run(db_session, date(2025, 4, 10))
    # February is left to the user (recorded by hand / already paid)
    assert [p[0] for p in payments(client, loan["id"])] == ["2025-03-05", "2025-04-05"]


def test_emi_recorded_by_hand_is_not_paid_twice(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    client.post(f"{API}/{loan['id']}/payments", json={"payment_date": "2025-02-03", "amount": "8678.24"})

    result = run(db_session, date(2025, 3, 10))

    # February was paid by hand - only March is posted
    assert result["transactions_created"] == 1
    assert payments(client, loan["id"]) == [("2025-02-03", EMI, False), ("2025-03-05", EMI, True)]


def test_job_posts_the_emi_in_force_on_every_date(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    client.post(
        f"{API}/{loan['id']}/rate-changes",
        json={"effective_date": "2025-03-01", "interest_rate": "9", "adjustment": "EMI", "emi_amount": "9000"},
    )

    run(db_session, date(2025, 4, 10))

    rows = client.get(f"{API}/{loan['id']}/payments").json()
    assert [(p["payment_date"], Decimal(p["amount"]), Decimal(p["interest_rate"])) for p in rows] == [
        ("2025-02-05", EMI, Decimal("8.5")),
        ("2025-03-05", Decimal("9000"), Decimal("9")),
        ("2025-04-05", Decimal("9000"), Decimal("9")),
    ]
    # the recurring page shows the EMI now in force
    assert Decimal(client.get("/recurring-transactions").json()[0]["amount"]) == Decimal("-9000")


SMALL_LOAN = {"name": "Small", "principal_amount": "20000", "interest_rate": "12", "tenure_months": 2, "emi_amount": "10500"}


def test_last_emi_is_what_is_left_then_auto_pay_completes(client, liability_payload, auto_pay_body, db_session, seed):
    # 20000 @ 12%, EMI 10500 as per the lender:
    # Feb  interest 200.00 -> 9700.00 left;  Mar  9700.00 + 97.00 = 9797.00
    small = client.post(API, json={**liability_payload, **SMALL_LOAN}).json()
    turn_on(client, small["id"], auto_pay_body)

    result = run(db_session, date(2025, 12, 31))

    assert result["transactions_created"] == 2
    amounts = [p[1] for p in payments(client, small["id"])]
    assert amounts == [Decimal("10500"), Decimal("9797")]
    data = liability(client, small["id"])
    assert data["is_fully_paid"] is True
    assert data["auto_pay"]["status"] == "COMPLETED"
    assert data["auto_pay"]["next_run_date"] is None
    assert balance(db_session, seed) == Decimal("10000") - sum(amounts)


def test_a_prepayment_that_repays_the_loan_stops_the_auto_pay(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    run(db_session, date(2025, 2, 10))
    outstanding = liability(client, loan["id"])["outstanding_principal"]
    client.post(f"{API}/{loan['id']}/payments", json={"payment_date": "2025-02-20", "payment_type": "PREPAYMENT", "amount": outstanding})

    assert run(db_session, date(2025, 6, 10))["transactions_created"] == 0
    assert recurring(db_session).status == "COMPLETED"


def test_closing_the_loan_stops_and_reopening_restarts_from_today(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    run(db_session, date(2025, 2, 10))

    data = client.put(f"{API}/{loan['id']}/status", json={"status": "CLOSED", "closed_date": "2025-02-20"}).json()
    assert (data["auto_pay"]["status"], data["auto_pay"]["next_run_date"]) == ("COMPLETED", None)
    assert run(db_session, date(2025, 6, 10))["transactions_created"] == 0

    data = client.put(f"{API}/{loan['id']}/status", json={"status": "ACTIVE"}).json()
    assert data["auto_pay"]["status"] == "ACTIVE"
    # the EMIs due while it was closed are not posted
    assert data["auto_pay"]["next_run_date"] >= date.today().isoformat()


def test_a_closed_loan_is_never_posted_even_if_the_recurring_was_resumed(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    db_session.get(Liability, uuid.UUID(loan["id"])).status = "CLOSED"
    db_session.get(Liability, uuid.UUID(loan["id"])).closed_date = date(2025, 1, 20)
    db_session.commit()

    assert run(db_session, date(2025, 6, 10))["transactions_created"] == 0
    assert recurring(db_session).status == "COMPLETED"


def test_job_of_all_users_and_via_the_api(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body, start_date=(date.today() - timedelta(days=40)).isoformat())
    # POST /recurring-transactions/process posts the user's due EMIs now
    response = client.post("/recurring-transactions/process")
    assert response.status_code == 200
    assert response.json()["transactions_created"] >= 1
    assert all(p[2] for p in payments(client, loan["id"]))


# -----------------------------
# Pause (decision: paused EMIs show as overdue)
# -----------------------------
def test_paused_auto_pay_posts_nothing_and_emis_show_overdue(client, loan, auto_pay_body, db_session):
    today = date.today()
    first_emi = today - timedelta(days=65)
    created = client.post(
        API,
        json={**{k: v for k, v in loan.items() if k in ("liability_type", "principal_amount", "interest_rate", "tenure_months")},
              "name": "Paused Loan", "start_date": (first_emi - timedelta(days=30)).isoformat(), "first_emi_date": first_emi.isoformat()},
    ).json()
    auto_pay = turn_on(client, created["id"], auto_pay_body, start_date=first_emi.isoformat())["auto_pay"]
    client.put(f"/recurring-transactions/{auto_pay['recurring_transaction_id']}/status", json={"status": "PAUSED"})

    assert run(db_session, today)["transactions_created"] == 0
    data = liability(client, created["id"])
    assert data["auto_pay"]["status"] == "PAUSED"
    assert data["is_overdue"] is True
    assert data["overdue_emis"] >= 2

    # resumed without skipping: the missed EMIs are posted, nothing is overdue
    client.put(f"/recurring-transactions/{auto_pay['recurring_transaction_id']}/status", json={"status": "ACTIVE", "skip_missed": False})
    run(db_session, today)
    assert liability(client, created["id"])["is_overdue"] is False


# -----------------------------
# Managed from the loan
# -----------------------------
def test_recurring_edit_is_blocked_but_pause_and_delete_work(client, loan, auto_pay_body, recurring_payload, db_session):
    auto_pay = turn_on(client, loan["id"], auto_pay_body)["auto_pay"]
    recurring_id = auto_pay["recurring_transaction_id"]

    response = client.put(f"/recurring-transactions/{recurring_id}", json={**recurring_payload, "name": "EMI - SBI Home Loan"})
    assert response.status_code == 400
    assert response.json()["detail"] == "This recurring transaction is the EMI auto-pay of a loan - change it from the loan."

    assert client.put(f"/recurring-transactions/{recurring_id}/status", json={"status": "PAUSED"}).status_code == 200

    # deleting it on the recurring page turns the auto-pay off
    assert client.delete(f"/recurring-transactions/{recurring_id}").status_code == 200
    assert liability(client, loan["id"])["auto_pay"] is None


def test_update_auto_pay(client, loan, auto_pay_body, seed, db_session):
    turn_on(client, loan["id"], auto_pay_body)

    # before anything is posted the start can still move
    response = client.put(
        f"{API}/{loan['id']}/auto-pay",
        json={**auto_pay_body, "subcategory_id": None, "start_date": "2025-04-01", "description": "Home loan EMI"},
    )
    assert response.status_code == 200, response.text
    data = response.json()["auto_pay"]
    assert (data["subcategory_id"], data["description"], data["next_run_date"]) == (None, "Home loan EMI", "2025-04-05")

    run(db_session, date(2025, 4, 10))
    data = client.put(f"{API}/{loan['id']}/auto-pay", json={**auto_pay_body, "start_date": "2025-01-01"}).json()["auto_pay"]
    # posted already - the start stays
    assert data["start_date"] == "2025-04-01"
    assert client.put(f"{API}/{loan['id']}/auto-pay", json={**auto_pay_body, "account_id": 999}).status_code == 400


def test_turn_off_keeps_posted_transactions_and_payments(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    run(db_session, date(2025, 3, 10))

    response = client.delete(f"{API}/{loan['id']}/auto-pay")
    assert response.status_code == 200
    assert response.json()["message"] == "Auto-pay turned off"

    db_session.expire_all()
    assert db_session.query(RecurringTransaction).count() == 0
    assert db_session.query(Transaction).count() == 2
    assert [t.recurring_transaction_id for t in db_session.query(Transaction)] == [None, None]
    # the loan payments are kept, still linked to their transaction
    assert [p[:2] for p in payments(client, loan["id"])] == [("2025-02-05", EMI), ("2025-03-05", EMI)]
    assert all(p["transaction_id"] for p in client.get(f"{API}/{loan['id']}/payments").json())
    assert liability(client, loan["id"])["auto_pay"] is None


def test_deleting_the_loan_turns_the_auto_pay_off(client, loan, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    run(db_session, date(2025, 2, 10))

    assert client.delete(f"{API}/{loan['id']}").status_code == 200
    db_session.expire_all()
    assert db_session.query(RecurringTransaction).count() == 0
    # the money really left the account - the transaction stays
    assert db_session.query(Transaction).count() == 1


def test_loan_edit_moves_the_emi_day_and_needs_a_schedule(client, loan, liability_payload, auto_pay_body, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    run(db_session, date(2025, 2, 10))

    response = client.put(f"{API}/{loan['id']}", json={**liability_payload, "first_emi_date": "2025-02-10"})
    assert response.status_code == 200, response.text
    assert (response.json()["auto_pay"]["day_of_month"], response.json()["auto_pay"]["next_run_date"]) == (10, "2025-03-10")

    response = client.put(f"{API}/{loan['id']}", json={**liability_payload, "tenure_months": None})
    assert response.status_code == 400
    assert response.json()["detail"] == "Turn off auto-pay before removing the EMI schedule."


# -----------------------------
# Calendar
# -----------------------------
def test_calendar_shows_the_emi_of_every_date_until_the_loan_ends(client, liability_payload, auto_pay_body, db_session):
    small = client.post(API, json={**liability_payload, **SMALL_LOAN}).json()
    turn_on(client, small["id"], auto_pay_body)

    occurrences = client.get("/recurring-transactions/calendar", params={"start_date": "2025-01-01", "end_date": "2025-12-31"}).json()["occurrences"]

    # 2 EMIs - not one every month forever; the last one smaller
    assert [(o["date"], Decimal(o["amount"])) for o in occurrences] == [
        ("2025-02-05", Decimal("-10500")),
        ("2025-03-05", Decimal("-9797")),
    ]


# -----------------------------
# Budgets (decision: the whole EMI counts as spending)
# -----------------------------
def test_posted_emi_counts_in_the_budget_in_full(client, loan, auto_pay_body, budget_payload, db_session):
    turn_on(client, loan["id"], auto_pay_body)
    run(db_session, date(2025, 2, 10))
    budget = client.post("/budgets", json=budget_payload).json()

    report = client.get(f"/budgets/{budget['id']}/report", params={"as_of": "2025-02-15"}).json()
    household = next(x for x in report["items"] if x["category_name"] == "Household")
    assert Decimal(household["spent_amount"]) == EMI


# -----------------------------
# Bank statement import (decision: EMIs already recorded are not imported twice)
# -----------------------------
def statement_row(seed, txn_date, amount, description="ACH D- SBI HOME LOAN", **values):
    return {
        "txn_date": txn_date,
        "description": description,
        "amount": amount,
        "type_id": seed["expense_type_id"],
        "category_id": seed["household_id"],
        "subcategory_id": None,
        "account_id": seed["bank_account_id"],
        **values,
    }


@pytest.fixture()
def posted(client, loan, auto_pay_body, db_session):
    """Feb and Mar EMIs posted by the auto-pay."""
    turn_on(client, loan["id"], auto_pay_body)
    run(db_session, date(2025, 3, 10))
    return loan


def test_import_preview_finds_the_emis_already_recorded(client, posted, seed):
    rows = [
        # the bank debited a day after the due date
        {"txn_date": "2025-02-06", "amount": "-8678.24", "description": "ACH SBI"},
        # same EMI again in the file: matches once only
        {"txn_date": "2025-02-06", "amount": "-8678.24"},
        # 6 days off: another payment
        {"txn_date": "2025-03-11", "amount": "-8678.24"},
        {"txn_date": "2025-03-05", "amount": "-8678.23"},
        {"txn_date": "2025-03-05", "amount": "8678.24"},
        {"txn_date": "2025-03-01", "amount": "-8678.24"},
    ]
    response = client.post(f"{API}/import-matches", json={"account_id": seed["bank_account_id"], "rows": rows})
    assert response.status_code == 200, response.text
    matches = response.json()["matches"]

    assert [(m["index"], m["txn_date"], m["liability_name"], m["is_auto_paid"]) for m in matches] == [
        (0, "2025-02-05", "SBI Home Loan", True),
        (5, "2025-03-05", "SBI Home Loan", True),
    ]
    assert Decimal(matches[0]["amount"]) == -EMI

    # another account is another debit
    other = client.post(f"{API}/import-matches", json={"account_id": 999, "rows": rows}).json()
    assert other["matches"] == []


def test_save_skips_the_emis_already_recorded(client, posted, seed, db_session):
    response = client.post(
        "/transactions/save",
        json={"data": [statement_row(seed, "2025-02-06", -8678.24), statement_row(seed, "2025-02-07", -450, description="SWIGGY")]},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert (data["saved"], data["emi_matched"]) == (1, 1)
    assert data["emi_matches"][0]["row"] == 1
    assert data["emi_matches"][0]["liability_name"] == "SBI Home Loan"

    db_session.expire_all()
    # 2 posted EMIs + the swiggy row - the bank EMI is not there twice
    assert db_session.query(Transaction).count() == 3
    # ... and the balance moved once for it
    assert balance(db_session, seed) == Decimal("10000") - 2 * EMI - Decimal("450")
    # the recorded EMI remembers the bank row it was matched with
    feb = db_session.query(Transaction).filter(Transaction.txn_date == date(2025, 2, 5)).one()
    assert feb.hash


def test_import_anyway_and_split_rows_are_imported(client, posted, seed, db_session):
    data = client.post(
        "/transactions/save",
        json={"data": [statement_row(seed, "2025-02-06", -8678.24, import_anyway=True)]},
    ).json()
    assert (data["saved"], data["emi_matched"]) == (1, 0)

    split = statement_row(
        seed, "2025-03-06", -8678.24,
        splits=[
            {"amount": -8000, "category_id": seed["household_id"]},
            {"amount": -678.24, "category_id": seed["food_id"], "subcategory_id": seed["groceries_id"]},
        ],
    )
    data = client.post("/transactions/save", json={"data": [split]}).json()
    assert data["emi_matched"] == 0
    assert data["split_transactions"] == 1


def test_emi_linked_by_hand_is_matched_too(client, loan, seed, db_session):
    # no auto-pay: the user imported the statement and linked the debit to the payment
    txn = Transaction(txn_date=date(2025, 2, 5), description="EMI", amount=-EMI, account_id=seed["bank_account_id"], user_id=1)
    db_session.add(txn)
    db_session.commit()
    client.post(f"{API}/{loan['id']}/payments", json={"payment_date": "2025-02-05", "amount": "8678.24", "transaction_id": txn.id})

    # importing the same statement again
    data = client.post("/transactions/save", json={"data": [statement_row(seed, "2025-02-05", -8678.24)]}).json()
    assert (data["saved"], data["emi_matched"]) == (0, 1)
    matches = client.post(f"{API}/import-matches", json={"account_id": seed["bank_account_id"], "rows": [{"txn_date": "2025-02-05", "amount": "-8678.24"}]}).json()
    assert matches["matches"][0]["is_auto_paid"] is False


def test_other_users_emis_never_match(client, posted, seed, db_session):
    db_session.add(Account(id=60, name="Other bank", user_id=2, current_balance=0))
    db_session.commit()
    response = client.post(f"{API}/import-matches", json={"account_id": 60, "rows": [{"txn_date": "2025-02-05", "amount": "-8678.24"}]})
    assert response.json()["matches"] == []
    assert db_session.query(LiabilityPayment).count() == 2
