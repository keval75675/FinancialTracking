import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.liability import Liability, LiabilityPayment
from app.models.models import Account, Transaction
from app.schemas.liability import LiabilityPaymentCreate, LiabilityRecordDueRequest
from app.services.liability_payment_service import LiabilityPaymentService
from app.services.liability_service import LiabilityService

API = "/liabilities"

# 20000 @ 12% for 2 months: interest 1% a month - easy to follow
SMALL_LOAN = {
    "name": "Small Loan",
    "liability_type": "PERSONAL_LOAN",
    "principal_amount": "20000",
    "interest_rate": "12",
    "start_date": "2025-01-01",
    "emi_amount": "10000",
    "first_emi_date": "2025-01-31",
}


# -----------------------------
# Helpers
# -----------------------------
def create_liability(client, payload, **overrides):
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def payments_url(liability_id):
    return f"{API}/{liability_id}/payments"


def add_payment(client, liability_id, **body):
    response = client.post(payments_url(liability_id), json=body)
    assert response.status_code == 200, response.text
    return response.json()


def get_liability(client, liability_id):
    return client.get(f"{API}/{liability_id}").json()


def ledger(client, liability_id):
    """[(date, type, amount, interest, principal, outstanding after)]"""
    return [
        (
            x["payment_date"],
            x["payment_type"],
            Decimal(x["amount"]),
            Decimal(x["interest_paid"]),
            Decimal(x["principal_paid"]),
            Decimal(x["outstanding_after"]),
        )
        for x in client.get(payments_url(liability_id)).json()
    ]


def add_transaction(db_session, amount, user_id=1, account_id=1, **values):
    txn = Transaction(
        txn_date=values.pop("txn_date", date(2025, 1, 31)),
        description=values.pop("description", "EMI SMALL LOAN"),
        amount=Decimal(str(amount)),
        account_id=account_id,
        user_id=user_id,
        **values,
    )
    db_session.add(txn)
    db_session.commit()
    return txn.id


def get_model(db_session, liability_id):
    db_session.expire_all()
    return db_session.get(Liability, uuid.UUID(str(liability_id)))


@pytest.fixture()
def loan(client):
    return create_liability(client, SMALL_LOAN)


# -----------------------------
# Create - split
# -----------------------------
def test_emi_is_split_into_interest_and_principal(client, loan):
    data = add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000", remarks=" Jan EMI ")

    assert data["id"]
    assert data["liability_id"] == loan["id"]
    assert data["payment_date"] == "2025-01-31"
    assert data["payment_type"] == "EMI"
    assert Decimal(data["amount"]) == Decimal("10000")
    assert data["principal_component"] is None
    assert data["interest_component"] is None
    assert data["remarks"] == "Jan EMI"
    assert data["user_id"] == 1
    assert data["transaction_id"] is None
    # 1% of 20000
    assert Decimal(data["interest_paid"]) == Decimal("200")
    assert Decimal(data["principal_paid"]) == Decimal("9800")
    assert Decimal(data["charges_paid"]) == Decimal("0")
    assert Decimal(data["outstanding_after"]) == Decimal("10200")
    assert data["is_auto_split"] is True


def test_liability_reflects_the_payments(client, loan):
    add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")

    data = get_liability(client, loan["id"])
    assert data["payments_count"] == 1
    assert data["emi_paid_count"] == 1
    assert Decimal(data["total_paid"]) == Decimal("10000")
    assert Decimal(data["principal_paid"]) == Decimal("9800")
    assert Decimal(data["interest_paid"]) == Decimal("200")
    assert Decimal(data["outstanding_principal"]) == Decimal("10200")
    assert Decimal(data["progress_percentage"]) == Decimal("49")
    assert data["last_payment_date"] == "2025-01-31"
    assert data["next_due_date"] == "2025-02-28"
    assert data["remaining_emis"] == 2
    # 102 + 3.02
    assert Decimal(data["remaining_interest"]) == Decimal("105.02")


def test_loan_repaid_with_the_last_smaller_emi(client, loan):
    add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")
    add_payment(client, loan["id"], payment_date="2025-02-28", amount="10000")
    last = add_payment(client, loan["id"], payment_date="2025-03-31", amount="305.02")

    assert Decimal(last["outstanding_after"]) == Decimal("0")
    data = get_liability(client, loan["id"])
    assert data["is_fully_paid"] is True
    assert Decimal(data["progress_percentage"]) == Decimal("100")
    assert data["next_due_date"] is None
    assert data["remaining_emis"] == 0
    assert Decimal(data["interest_paid"]) == Decimal("305.02")


def test_prepayment_is_all_principal_and_shortens_the_loan(client, liability_payload):
    home = create_liability(client, liability_payload)
    before = home["remaining_emis"]

    data = add_payment(client, home["id"], payment_date="2025-01-20", payment_type="PREPAYMENT", amount="100000")
    assert Decimal(data["principal_paid"]) == Decimal("100000")
    assert Decimal(data["interest_paid"]) == Decimal("0")

    after = get_liability(client, home["id"])
    assert Decimal(after["outstanding_principal"]) == Decimal("900000")
    assert Decimal(after["monthly_emi"]) == Decimal("8678.24")
    assert after["remaining_emis"] < before
    # prepayment is not an EMI - the first EMI is still due
    assert after["emi_paid_count"] == 0
    assert after["next_due_date"] == "2025-02-05"


def test_charges_do_not_reduce_the_principal(client, loan):
    # a split sent with charges is ignored
    data = add_payment(
        client,
        loan["id"],
        payment_date="2025-01-05",
        payment_type="CHARGES",
        amount="590",
        principal_component="500",
        interest_component="90",
        remarks="Processing fee",
    )
    assert Decimal(data["charges_paid"]) == Decimal("590")
    assert Decimal(data["principal_paid"]) == Decimal("0")
    assert Decimal(data["interest_paid"]) == Decimal("0")
    assert data["principal_component"] is None
    assert Decimal(data["outstanding_after"]) == Decimal("20000")

    liability = get_liability(client, loan["id"])
    assert Decimal(liability["charges_paid"]) == Decimal("590")
    assert Decimal(liability["total_paid"]) == Decimal("590")
    assert liability["emi_paid_count"] == 0


def test_manual_split_as_per_lender_statement(client, loan):
    data = add_payment(
        client,
        loan["id"],
        payment_date="2025-01-31",
        amount="10000",
        principal_component="9795.50",
        interest_component="204.50",
    )
    assert data["is_auto_split"] is False
    assert Decimal(data["principal_component"]) == Decimal("9795.50")
    assert Decimal(data["interest_component"]) == Decimal("204.50")
    assert Decimal(data["principal_paid"]) == Decimal("9795.50")
    assert Decimal(data["interest_paid"]) == Decimal("204.50")
    assert Decimal(data["outstanding_after"]) == Decimal("10204.50")


# -----------------------------
# Create - validation
# -----------------------------
def test_create_rejects_invalid_payloads(client, loan):
    body = {"payment_date": "2025-01-31", "amount": "10000"}
    invalid = [
        {"amount": "0"},
        {"amount": "-10"},
        {"amount": "0.001"},
        {"amount": None},
        {"payment_date": None},
        {"payment_type": "REFUND"},
        # both components or neither
        {"principal_component": "9800"},
        {"interest_component": "200"},
        # must add up to the amount
        {"principal_component": "9800", "interest_component": "100"},
        {"principal_component": "-1", "interest_component": "10001"},
    ]
    for override in invalid:
        response = client.post(payments_url(loan["id"]), json={**body, **override})
        assert response.status_code == 422, (override, response.text)


def test_validation_messages(client, loan):
    def message(**override):
        body = {"payment_date": "2025-01-31", "amount": "10000", **override}
        response = client.post(payments_url(loan["id"]), json=body)
        assert response.status_code == 422
        return response.json()["detail"][0]["msg"]

    assert "Amount must be greater than zero" in message(amount="0")
    assert "payment_type must be one of" in message(payment_type="REFUND")
    assert "Enter both principal and interest components, or neither" in message(principal_component="1")
    assert "must add up to the amount" in message(principal_component="1", interest_component="1")


def test_create_business_rules(client, loan):
    def error(**body):
        response = client.post(payments_url(loan["id"]), json=body)
        assert response.status_code == 400, response.text
        return response.json()["detail"]

    assert error(payment_date="2024-12-31", amount="100") == (
        "Payment date must be on or after the liability start date."
    )
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert error(payment_date=tomorrow, amount="100") == "Payment date cannot be in the future."
    assert error(payment_date="2025-01-10", payment_type="PREPAYMENT", amount="20000.01") == (
        "Payment of 20000.01 on 2025-01-10 exceeds the outstanding principal of 20000.00."
    )
    # a manual split is checked against the outstanding principal too
    assert error(
        payment_date="2025-01-31", amount="20100", principal_component="20001", interest_component="99"
    ) == "Payment of 20100.00 on 2025-01-31 exceeds the outstanding principal of 20000.00."

    # nothing was saved
    assert client.get(payments_url(loan["id"])).json() == []


def test_cannot_add_payment_to_a_closed_liability(client, loan):
    client.put(f"{API}/{loan['id']}/status", json={"status": "CLOSED", "closed_date": "2025-02-01"})

    response = client.post(payments_url(loan["id"]), json={"payment_date": "2025-01-31", "amount": "10000"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Liability is closed. Reopen it to add payments."


def test_payments_of_another_users_liability_are_not_found(client, db_session):
    other = Liability(
        name="Other user loan",
        liability_type="PERSONAL_LOAN",
        principal_amount=Decimal("1000"),
        interest_rate=Decimal("0"),
        interest_type="REDUCING",
        start_date=date(2025, 1, 1),
        status="ACTIVE",
        user_id=2,
    )
    db_session.add(other)
    db_session.commit()

    assert client.get(payments_url(other.id)).status_code == 404
    response = client.post(payments_url(other.id), json={"payment_date": "2025-01-31", "amount": "10"})
    assert response.status_code == 404
    assert response.json()["detail"] == "Liability not found"
    assert client.post(f"{payments_url(other.id)}/record-due").status_code == 404


# -----------------------------
# Ledger order
# -----------------------------
def test_back_dated_payment_re_splits_the_later_payments(client, loan):
    add_payment(client, loan["id"], payment_date="2025-02-28", amount="10000")
    # alone, the Feb EMI is charged interest on the full 20000
    assert ledger(client, loan["id"])[0][3] == Decimal("200")

    add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")

    assert ledger(client, loan["id"]) == [
        ("2025-01-31", "EMI", Decimal("10000"), Decimal("200"), Decimal("9800"), Decimal("10200")),
        ("2025-02-28", "EMI", Decimal("10000"), Decimal("102"), Decimal("9898"), Decimal("302")),
    ]


def test_same_day_emi_is_applied_before_prepayment(client, loan):
    # entered prepayment first
    add_payment(client, loan["id"], payment_date="2025-01-31", payment_type="PREPAYMENT", amount="5000")
    add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")

    assert ledger(client, loan["id"]) == [
        ("2025-01-31", "EMI", Decimal("10000"), Decimal("200"), Decimal("9800"), Decimal("10200")),
        ("2025-01-31", "PREPAYMENT", Decimal("5000"), Decimal("0"), Decimal("5000"), Decimal("5200")),
    ]


def test_prepayment_lowers_the_interest_of_later_emis(client, loan):
    add_payment(client, loan["id"], payment_date="2025-01-15", payment_type="PREPAYMENT", amount="10000")
    emi = add_payment(client, loan["id"], payment_date="2025-01-31", amount="5000")
    # 1% of the 10000 left
    assert Decimal(emi["interest_paid"]) == Decimal("100")
    assert Decimal(emi["outstanding_after"]) == Decimal("5100")


# -----------------------------
# Update / Delete
# -----------------------------
def test_update_payment(client, loan):
    created = add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")

    response = client.put(
        f"{payments_url(loan['id'])}/{created['id']}",
        json={"payment_date": "2025-01-31", "amount": "12000", "remarks": "Paid extra"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["id"] == created["id"]
    assert Decimal(data["amount"]) == Decimal("12000")
    assert Decimal(data["principal_paid"]) == Decimal("11800")
    assert data["remarks"] == "Paid extra"
    assert Decimal(get_liability(client, loan["id"])["outstanding_principal"]) == Decimal("8200")


def test_update_to_manual_split_and_back(client, loan):
    created = add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")
    url = f"{payments_url(loan['id'])}/{created['id']}"

    data = client.put(
        url,
        json={"payment_date": "2025-01-31", "amount": "10000", "principal_component": "9000", "interest_component": "1000"},
    ).json()
    assert data["is_auto_split"] is False
    assert Decimal(data["interest_paid"]) == Decimal("1000")

    data = client.put(url, json={"payment_date": "2025-01-31", "amount": "10000"}).json()
    assert data["is_auto_split"] is True
    assert Decimal(data["interest_paid"]) == Decimal("200")


def test_update_payment_errors(client, loan):
    created = add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")
    url = f"{payments_url(loan['id'])}/{created['id']}"

    # the payment's own old amount does not count against the new one
    response = client.put(url, json={"payment_date": "2025-01-31", "payment_type": "PREPAYMENT", "amount": "20000"})
    assert response.status_code == 200, response.text

    response = client.put(url, json={"payment_date": "2025-01-31", "payment_type": "PREPAYMENT", "amount": "20001"})
    assert response.status_code == 400
    assert "exceeds the outstanding principal" in response.json()["detail"]

    response = client.put(url, json={"payment_date": "2024-12-01", "amount": "100"})
    assert response.status_code == 400

    response = client.put(f"{payments_url(loan['id'])}/{uuid.uuid4()}", json={"payment_date": "2025-01-31", "amount": "1"})
    assert response.status_code == 404
    assert response.json()["detail"] == "Payment not found"


def test_payment_of_another_liability_is_not_found(client, loan, liability_payload):
    other = create_liability(client, liability_payload)
    payment = add_payment(client, other["id"], payment_date="2025-02-05", amount="8678.24")

    url = f"{payments_url(loan['id'])}/{payment['id']}"
    assert client.put(url, json={"payment_date": "2025-01-31", "amount": "1"}).status_code == 404
    assert client.delete(url).status_code == 404


def test_update_and_delete_allowed_on_closed_liability(client, loan):
    created = add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")
    client.put(f"{API}/{loan['id']}/status", json={"status": "CLOSED", "closed_date": "2025-02-01"})
    url = f"{payments_url(loan['id'])}/{created['id']}"

    assert client.put(url, json={"payment_date": "2025-01-31", "amount": "9000"}).status_code == 200
    assert client.delete(url).status_code == 200


def test_delete_payment_restores_the_outstanding(client, loan):
    first = add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")
    add_payment(client, loan["id"], payment_date="2025-02-28", amount="10000")

    response = client.delete(f"{payments_url(loan['id'])}/{first['id']}")
    assert response.status_code == 200
    assert response.json()["message"] == "Payment deleted successfully"

    # the Feb EMI is now charged interest on the full principal
    assert ledger(client, loan["id"]) == [
        ("2025-02-28", "EMI", Decimal("10000"), Decimal("200"), Decimal("9800"), Decimal("10200")),
    ]
    assert client.delete(f"{payments_url(loan['id'])}/{first['id']}").status_code == 404


# -----------------------------
# Linked transaction
# -----------------------------
def test_link_payment_to_a_transaction(client, loan, db_session, seed):
    txn_id = add_transaction(db_session, "-10000")

    data = add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000", transaction_id=txn_id)
    assert data["transaction_id"] == txn_id
    assert data["transaction_date"] == "2025-01-31"
    assert data["transaction_description"] == "EMI SMALL LOAN"
    assert Decimal(data["transaction_amount"]) == Decimal("-10000")
    assert data["account_name"] == "HDFC Savings"

    listed = client.get(payments_url(loan["id"])).json()[0]
    assert listed["account_name"] == "HDFC Savings"

    # the transaction and the account balance are never touched
    db_session.expire_all()
    assert Decimal(str(db_session.get(Transaction, txn_id).amount)) == Decimal("-10000")
    assert Decimal(str(db_session.get(Account, seed["bank_account_id"]).current_balance)) == Decimal("10000")


def test_transaction_link_rules(client, loan, db_session, seed):
    money_in = add_transaction(db_session, "5000", description="Salary")
    db_session.add(Account(id=60, name="Other bank", user_id=2, current_balance=0))
    db_session.commit()
    other_users = add_transaction(db_session, "-10000", user_id=2, account_id=60)
    linked = add_transaction(db_session, "-10000")
    add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000", transaction_id=linked)

    def error(transaction_id):
        response = client.post(
            payments_url(loan["id"]),
            json={"payment_date": "2025-02-28", "amount": "10000", "transaction_id": transaction_id},
        )
        assert response.status_code == 400, response.text
        return response.json()["detail"]

    assert error(999) == "Transaction not found."
    assert error(other_users) == "Transaction not found."
    assert error(money_in) == "Only money out transactions can be linked to a payment."
    assert error(linked) == "Transaction is already linked to another liability payment."


def test_update_keeps_and_clears_the_link(client, loan, db_session, seed):
    txn_id = add_transaction(db_session, "-10000")
    created = add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000", transaction_id=txn_id)
    url = f"{payments_url(loan['id'])}/{created['id']}"

    # linked to itself is not a duplicate
    data = client.put(url, json={"payment_date": "2025-01-31", "amount": "10000", "transaction_id": txn_id}).json()
    assert data["transaction_id"] == txn_id

    data = client.put(url, json={"payment_date": "2025-01-31", "amount": "10000"}).json()
    assert data["transaction_id"] is None
    assert data["account_name"] is None


# -----------------------------
# Record due EMIs
# -----------------------------
def record_due(db_session, liability_id, today, up_to=None):
    return LiabilityPaymentService.record_due(
        db_session,
        get_model(db_session, liability_id),
        LiabilityRecordDueRequest(up_to=up_to),
        1,
        today=today,
    )


def test_record_due_catches_up_every_unpaid_emi(client, liability_payload, db_session):
    home = create_liability(client, liability_payload)

    result = record_due(db_session, home["id"], today=date(2025, 5, 10))

    assert result["payments_created"] == 4
    assert [x["payment_date"] for x in result["payments"]] == [
        date(2025, 2, 5), date(2025, 3, 5), date(2025, 4, 5), date(2025, 5, 5),
    ]
    assert {x["amount"] for x in result["payments"]} == {Decimal("8678.24")}
    assert all(x["payment_type"] == "EMI" and x["is_auto_split"] for x in result["payments"])
    assert result["amount_recorded"] == Decimal("34712.96")

    liability = result["liability"]
    assert liability["emi_paid_count"] == 4
    assert liability["next_due_date"] == date(2025, 6, 5)
    assert liability["overdue_emis"] == 0

    # running again the same day adds nothing
    again = record_due(db_session, home["id"], today=date(2025, 5, 10))
    assert again["payments_created"] == 0
    assert again["amount_recorded"] == Decimal("0")


def test_record_due_up_to_a_date_and_never_in_the_future(client, liability_payload, db_session):
    home = create_liability(client, liability_payload)

    result = record_due(db_session, home["id"], today=date(2025, 5, 10), up_to=date(2025, 3, 4))
    assert [x["payment_date"] for x in result["payments"]] == [date(2025, 2, 5)]

    # a future date is capped at today
    result = record_due(db_session, home["id"], today=date(2025, 5, 10), up_to=date(2026, 1, 1))
    assert [x["payment_date"] for x in result["payments"]] == [
        date(2025, 3, 5), date(2025, 4, 5), date(2025, 5, 5),
    ]


def test_record_due_continues_after_the_emis_already_paid(client, loan, db_session):
    add_payment(client, loan["id"], payment_date="2025-02-02", amount="10000", remarks="paid late")

    result = record_due(db_session, loan["id"], today=date(2025, 2, 28))
    # instalment 1 is paid - instalment 2 is recorded on its due date
    assert [x["payment_date"] for x in result["payments"]] == [date(2025, 2, 28)]


def test_record_due_stops_when_the_loan_is_repaid(client, loan, db_session):
    result = record_due(db_session, loan["id"], today=date(2025, 12, 31))

    assert [(x["payment_date"], x["amount"]) for x in result["payments"]] == [
        (date(2025, 1, 31), Decimal("10000.00")),
        (date(2025, 2, 28), Decimal("10000.00")),
        # last EMI is just what is left
        (date(2025, 3, 31), Decimal("305.02")),
    ]
    assert result["liability"]["is_fully_paid"] is True
    assert result["liability"]["outstanding_principal"] == Decimal("0")


def test_record_due_around_an_existing_prepayment(client, loan, db_session):
    add_payment(client, loan["id"], payment_date="2025-02-10", payment_type="PREPAYMENT", amount="10000")

    result = record_due(db_session, loan["id"], today=date(2025, 12, 31))

    assert [(x["payment_date"], x["amount"]) for x in result["payments"]] == [
        (date(2025, 1, 31), Decimal("10000.00")),
        # 200 left after the prepayment + 2.00 interest
        (date(2025, 2, 28), Decimal("202.00")),
    ]
    assert result["liability"]["is_fully_paid"] is True


def test_record_due_errors(client, loan, db_session):
    borrowed = create_liability(
        client,
        {"name": "Friend", "liability_type": "BORROWED", "principal_amount": "1000", "start_date": "2025-01-01"},
    )
    with pytest.raises(HTTPException) as error:
        record_due(db_session, borrowed["id"], today=date(2025, 5, 1))
    assert error.value.status_code == 400
    assert error.value.detail == "Liability has no EMI schedule. Set the tenure or EMI amount."

    client.put(f"{API}/{loan['id']}/status", json={"status": "CLOSED", "closed_date": "2025-02-01"})
    with pytest.raises(HTTPException) as error:
        record_due(db_session, loan["id"], today=date(2025, 5, 1))
    assert error.value.detail == "Liability is closed. Reopen it to add payments."


def test_record_due_endpoint(client, liability_payload):
    today = date.today()
    start = today - timedelta(days=100)
    home = create_liability(
        client,
        liability_payload,
        start_date=start.isoformat(),
        first_emi_date=(start + timedelta(days=30)).isoformat(),
    )

    # no body = up to today
    response = client.post(f"{payments_url(home['id'])}/record-due")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["payments_created"] == 3
    assert data["liability"]["emi_paid_count"] == 3
    assert data["liability"]["is_overdue"] is False
    assert len(client.get(payments_url(home["id"])).json()) == 3

    response = client.post(f"{payments_url(home['id'])}/record-due", json={"up_to": None})
    assert response.json()["payments_created"] == 0


# -----------------------------
# Service (today injected)
# -----------------------------
def test_future_check_uses_today(client, loan, db_session):
    liability = get_model(db_session, loan["id"])
    data = LiabilityPaymentCreate(payment_date=date(2025, 2, 1), amount=Decimal("100"))

    with pytest.raises(HTTPException) as error:
        LiabilityPaymentService.create(db_session, liability, data, 1, today=date(2025, 1, 31))
    assert error.value.detail == "Payment date cannot be in the future."

    created = LiabilityPaymentService.create(db_session, liability, data, 1, today=date(2025, 2, 1))
    assert created["payment_date"] == date(2025, 2, 1)


def test_list_is_oldest_first_with_running_outstanding(client, loan, db_session):
    add_payment(client, loan["id"], payment_date="2025-02-28", amount="10000")
    add_payment(client, loan["id"], payment_date="2025-01-05", payment_type="CHARGES", amount="100")
    add_payment(client, loan["id"], payment_date="2025-01-31", amount="10000")

    rows = ledger(client, loan["id"])
    assert [r[0] for r in rows] == ["2025-01-05", "2025-01-31", "2025-02-28"]
    assert [r[5] for r in rows] == [Decimal("20000"), Decimal("10200"), Decimal("302")]

    # what the liability shows is the last running balance
    data = LiabilityService.map_liability(get_model(db_session, loan["id"]), today=date(2025, 3, 1))
    assert data["outstanding_principal"] == Decimal("302.00")
    db_session.expire_all()
    assert db_session.query(LiabilityPayment).count() == 3
