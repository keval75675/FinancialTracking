"""
Payments of a holding: DEPOSIT / WITHDRAWAL (SSY, NSC ...) and BUY / SELL
(gold grams). Every payment changes the holding right away; editing /
deleting a payment reverses it exactly (cost_amount).
"""
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models.investment_account import InvestmentAccount
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.investment_transaction import InvestmentTransaction

API = "/investment-holdings"
D = Decimal


# -----------------------------
# Helpers / fixtures
# -----------------------------
def add_account(db_session, name, account_type, user_id=1):
    account = InvestmentAccount(id=uuid.uuid4(), name=name, account_type=account_type, user_id=user_id)
    db_session.add(account)
    db_session.commit()
    return str(account.id)


def add_master(db_session, investment_type, code, name, user_id=1):
    item = InvestmentMaster(id=uuid.uuid4(), investment_type=investment_type, code=code, name=name, user_id=user_id)
    db_session.add(item)
    db_session.commit()
    return str(item.id)


def create_holding(client, payload):
    response = client.post(API, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def pay(client, holding_id, expected=200, **body):
    response = client.post(f"{API}/{holding_id}/transactions", json=body)
    assert response.status_code == expected, response.text
    return response.json()


def payments(client, holding_id):
    response = client.get(f"{API}/{holding_id}/transactions")
    assert response.status_code == 200, response.text
    return response.json()


def holding_of(client, holding_id):
    return next(x for x in client.get(API).json() if x["id"] == holding_id)


def amounts(holding):
    """(units, invested, value) of a listed holding."""
    return (D(holding["units"]), D(holding["invested_amount"]), D(holding["current_value"]))


@pytest.fixture()
def setup(seed, db_session):
    return {
        "locker": add_account(db_session, "Home Locker", "GOLD"),
        "post_office": add_account(db_session, "Post Office", "SAVING_SCHEME"),
        "folios": add_account(db_session, "MF Folios", "MF"),
        "gold": add_master(db_session, "GOLD", "GOLD24K", "24K Coins"),
        "ssy": add_master(db_session, "SSY", "SSY-AANYA", "SSY - Aanya"),
        "fund": add_master(db_session, "MF", "119551", "Parag Parikh Flexi Cap", user_id=None),
    }


@pytest.fixture()
def ssy(client, setup):
    """Invested 9,00,000 - value 11,50,000 as per the passbook."""
    return create_holding(client, {
        "investment_account_id": setup["post_office"],
        "investment_id": setup["ssy"],
        "invested_amount": "900000",
        "current_value": "1150000",
    })


@pytest.fixture()
def gold(client, setup):
    """10 g at 6,000 / g, rate today 8,500 / g."""
    return create_holding(client, {
        "investment_account_id": setup["locker"],
        "investment_id": setup["gold"],
        "units": "10",
        "average_price": "6000",
        "current_price": "8500",
    })


# -----------------------------
# DEPOSIT / WITHDRAWAL (SSY)
# -----------------------------
def test_deposit_raises_invested_and_value(client, db_session, ssy):
    result = pay(client, ssy["id"], transaction_date="2025-04-04", transaction_type="DEPOSIT", amount="150000", remarks=" FY 2025-26 ")

    assert (result["transaction_type"], D(result["amount"]), D(result["cost_amount"])) == ("DEPOSIT", D("150000.00"), D("150000.00"))
    assert (D(result["units"]), D(result["price"]), result["import_source"], result["remarks"]) == (D("0"), D("0"), "MANUAL", "FY 2025-26")
    assert result["investment_holding_id"] == ssy["id"]

    # the holding after the payment comes with it
    assert amounts(result["holding"]) == (D("1"), D("1050000.00"), D("1300000.00"))
    assert result["holding"]["payments_count"] == 1
    assert amounts(holding_of(client, ssy["id"])) == (D("1"), D("1050000.00"), D("1300000.00"))

    row = db_session.query(InvestmentTransaction).one()
    assert (row.investment_account_id, row.investment_id) == (uuid.UUID(ssy["investment_account_id"]), uuid.UUID(ssy["investment_id"]))


def test_withdrawal_takes_its_share_of_the_invested_amount(client, ssy):
    result = pay(client, ssy["id"], transaction_date="2025-05-10", transaction_type="WITHDRAWAL", amount="575000")

    # half the value -> half the invested amount
    assert D(result["cost_amount"]) == D("450000.00")
    assert amounts(result["holding"]) == (D("1"), D("450000.00"), D("575000.00"))


def test_withdrawal_above_the_value_is_refused(client, ssy):
    response = client.post(f"{API}/{ssy['id']}/transactions", json={"transaction_date": "2025-05-10", "transaction_type": "WITHDRAWAL", "amount": "1150000.01"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Withdrawal of 1150000.01 is more than the current value of 1150000.00."
    assert payments(client, ssy["id"]) == []


def test_deposits_count_in_the_net_worth(client, ssy):
    pay(client, ssy["id"], transaction_date="2025-04-04", transaction_type="DEPOSIT", amount="150000")

    components = {x["component"]: D(x["amount"]) for x in client.get("/financial-overview").json()["net_worth"]["components"]}
    assert components["SAVING_SCHEMES"] == D("1300000.00")


# -----------------------------
# BUY / SELL (gold)
# -----------------------------
def test_buy_gold_at_units_times_rate(client, gold):
    result = pay(client, gold["id"], transaction_date="2025-04-30", transaction_type="BUY", units="2.5", price="8000")

    assert (D(result["units"]), D(result["price"]), D(result["amount"]), D(result["cost_amount"])) == (D("2.5"), D("8000"), D("20000.00"), D("20000.00"))
    holding = result["holding"]
    # (60,000 + 20,000) / 12.5 g - valued at today's rate
    assert amounts(holding) == (D("12.5"), D("80000.00"), D("106250.00"))
    assert D(holding["average_price"]) == D("6400")


def test_buy_gold_with_making_charges(client, gold):
    result = pay(client, gold["id"], transaction_date="2025-04-30", transaction_type="BUY", units="2", price="8000", amount="17200", reference_no="INV-001")
    assert (D(result["amount"]), result["reference_no"]) == (D("17200.00"), "INV-001")
    assert D(result["holding"]["invested_amount"]) == D("77200.00")


def test_sell_gold_at_the_average_cost(client, gold):
    result = pay(client, gold["id"], transaction_date="2025-06-01", transaction_type="SELL", units="4", price="9000")

    assert (D(result["amount"]), D(result["cost_amount"])) == (D("36000.00"), D("24000.00"))
    assert amounts(result["holding"]) == (D("6"), D("36000.00"), D("51000.00"))


def test_cannot_sell_more_gold_than_held(client, gold):
    response = client.post(f"{API}/{gold['id']}/transactions", json={"transaction_date": "2025-06-01", "transaction_type": "SELL", "units": "10.5", "price": "9000"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Cannot sell 10.5 - only 10 left."


# -----------------------------
# Validation
# -----------------------------
@pytest.mark.parametrize(
    "body, message",
    [
        ({"transaction_type": "SIP", "amount": "100"}, "transaction_type must be one of"),
        ({"transaction_type": "BUY", "units": "1"}, "Units and price are required to buy / sell"),
        ({"transaction_type": "DEPOSIT", "units": "1", "price": "1", "amount": "1"}, "Units and price are for buy / sell only"),
        ({"transaction_type": "DEPOSIT"}, "Amount is required"),
        ({"transaction_type": "DEPOSIT", "amount": "0"}, "greater than 0"),
        ({"transaction_type": "BUY", "units": "0.0001", "price": "1"}, "Amount must be greater than zero"),
    ],
)
def test_payment_fields(client, ssy, body, message):
    response = client.post(f"{API}/{ssy['id']}/transactions", json={"transaction_date": "2025-04-04", **body})
    assert response.status_code == 422
    assert message in response.text


def test_payment_type_must_fit_the_holding(client, ssy, gold):
    response = client.post(f"{API}/{gold['id']}/transactions", json={"transaction_date": "2025-04-04", "transaction_type": "DEPOSIT", "amount": "1000"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Gold payments are BUY / SELL."

    response = client.post(f"{API}/{ssy['id']}/transactions", json={"transaction_date": "2025-04-04", "transaction_type": "BUY", "units": "1", "price": "1"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Sukanya Samriddhi Yojana payments are DEPOSIT / WITHDRAWAL."


def test_fund_holdings_take_no_payments(client, setup):
    fund = create_holding(client, {
        "investment_account_id": setup["folios"],
        "investment_id": setup["fund"],
        "units": "100",
        "average_price": "50",
        "current_price": "60",
    })
    response = client.post(f"{API}/{fund['id']}/transactions", json={"transaction_date": "2025-04-04", "transaction_type": "BUY", "units": "1", "price": "60"})
    assert response.status_code == 400
    assert "Mutual Fund holdings take no payments" in response.json()["detail"]


def test_payment_date_cannot_be_in_the_future(client, ssy):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    response = client.post(f"{API}/{ssy['id']}/transactions", json={"transaction_date": tomorrow, "transaction_type": "DEPOSIT", "amount": "1000"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Payment date cannot be in the future."


def test_holding_of_another_user_is_not_found(client, db_session, setup):
    other_account = add_account(db_session, "Other", "SAVING_SCHEME", user_id=2)
    holding = InvestmentHolding(
        id=uuid.uuid4(),
        investment_account_id=uuid.UUID(other_account),
        investment_id=uuid.UUID(setup["ssy"]),
        units=1,
        average_price=1,
        current_price=1,
        invested_amount=1,
        current_value=1,
        user_id=2,
    )
    db_session.add(holding)
    db_session.commit()

    assert client.get(f"{API}/{holding.id}/transactions").status_code == 404
    response = client.post(f"{API}/{holding.id}/transactions", json={"transaction_date": "2025-04-04", "transaction_type": "DEPOSIT", "amount": "1"})
    assert response.status_code == 404


# -----------------------------
# List
# -----------------------------
def test_payments_newest_first_without_imported_rows(client, db_session, ssy):
    pay(client, ssy["id"], transaction_date="2024-04-04", transaction_type="DEPOSIT", amount="150000")
    pay(client, ssy["id"], transaction_date="2025-04-04", transaction_type="DEPOSIT", amount="100000")
    pay(client, ssy["id"], transaction_date="2024-12-10", transaction_type="WITHDRAWAL", amount="5000")
    # imported row of the same account / investment - not a payment of the holding
    db_session.add(InvestmentTransaction(
        id=uuid.uuid4(),
        investment_account_id=uuid.UUID(ssy["investment_account_id"]),
        investment_id=uuid.UUID(ssy["investment_id"]),
        transaction_date=date(2025, 1, 1),
        transaction_type="SIP",
        units=0,
        price=0,
        amount=D("1"),
        user_id=1,
    ))
    db_session.commit()

    listed = payments(client, ssy["id"])
    assert [(x["transaction_date"], x["transaction_type"]) for x in listed] == [
        ("2025-04-04", "DEPOSIT"),
        ("2024-12-10", "WITHDRAWAL"),
        ("2024-04-04", "DEPOSIT"),
    ]
    assert holding_of(client, ssy["id"])["payments_count"] == 3


# -----------------------------
# Update
# -----------------------------
def test_update_a_deposit(client, ssy):
    payment = pay(client, ssy["id"], transaction_date="2025-04-04", transaction_type="DEPOSIT", amount="150000")

    response = client.put(
        f"{API}/{ssy['id']}/transactions/{payment['id']}",
        json={"transaction_date": "2025-04-05", "transaction_type": "DEPOSIT", "amount": "100000"},
    )
    assert response.status_code == 200, response.text
    result = response.json()

    assert (result["id"], result["transaction_date"], D(result["amount"])) == (payment["id"], "2025-04-05", D("100000.00"))
    assert amounts(result["holding"]) == (D("1"), D("1000000.00"), D("1250000.00"))
    assert len(payments(client, ssy["id"])) == 1


def test_update_a_deposit_into_a_withdrawal(client, ssy):
    payment = pay(client, ssy["id"], transaction_date="2025-04-04", transaction_type="DEPOSIT", amount="150000")
    response = client.put(
        f"{API}/{ssy['id']}/transactions/{payment['id']}",
        json={"transaction_date": "2025-04-04", "transaction_type": "WITHDRAWAL", "amount": "575000"},
    )
    assert response.status_code == 200, response.text
    assert amounts(response.json()["holding"]) == (D("1"), D("450000.00"), D("575000.00"))


def test_update_that_takes_out_too_much_changes_nothing(client, gold):
    payment = pay(client, gold["id"], transaction_date="2025-06-01", transaction_type="SELL", units="4", price="9000")
    response = client.put(
        f"{API}/{gold['id']}/transactions/{payment['id']}",
        json={"transaction_date": "2025-06-01", "transaction_type": "SELL", "units": "11", "price": "9000"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Cannot sell 11 - only 10 left."

    assert amounts(holding_of(client, gold["id"])) == (D("6"), D("36000.00"), D("51000.00"))
    assert D(payments(client, gold["id"])[0]["units"]) == D("4")


def test_update_unknown_payment(client, ssy):
    response = client.put(
        f"{API}/{ssy['id']}/transactions/{uuid.uuid4()}",
        json={"transaction_date": "2025-04-04", "transaction_type": "DEPOSIT", "amount": "1"},
    )
    assert response.status_code == 404


def test_payment_of_another_holding_is_not_found(client, ssy, gold):
    payment = pay(client, gold["id"], transaction_date="2025-04-30", transaction_type="BUY", units="1", price="8000")
    response = client.delete(f"{API}/{ssy['id']}/transactions/{payment['id']}")
    assert response.status_code == 404


# -----------------------------
# Delete
# -----------------------------
def test_delete_a_payment_reverses_it(client, gold):
    bought = pay(client, gold["id"], transaction_date="2025-04-30", transaction_type="BUY", units="2.5", price="8000")
    sold = pay(client, gold["id"], transaction_date="2025-06-01", transaction_type="SELL", units="4", price="9000")

    response = client.delete(f"{API}/{gold['id']}/transactions/{sold['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["message"] == "Payment deleted successfully"
    assert amounts(response.json()["holding"]) == (D("12.5"), D("80000.00"), D("106250.00"))

    response = client.delete(f"{API}/{gold['id']}/transactions/{bought['id']}")
    assert response.status_code == 200, response.text
    # back to where it started
    assert amounts(response.json()["holding"]) == (D("10"), D("60000.00"), D("85000.00"))
    assert response.json()["holding"]["payments_count"] == 0


def test_cannot_delete_a_deposit_above_the_updated_value(client, ssy):
    payment = pay(client, ssy["id"], transaction_date="2025-04-04", transaction_type="DEPOSIT", amount="150000")
    # value updated from the passbook, lower than the deposit
    response = client.put(f"{API}/{ssy['id']}", json={
        "investment_account_id": ssy["investment_account_id"],
        "investment_id": ssy["investment_id"],
        "invested_amount": "150000",
        "current_value": "100000",
    })
    assert response.status_code == 200, response.text

    response = client.delete(f"{API}/{ssy['id']}/transactions/{payment['id']}")
    assert response.status_code == 400
    assert "lower than the deposit of 150000.00" in response.json()["detail"]
    assert len(payments(client, ssy["id"])) == 1


def test_delete_unknown_payment(client, ssy):
    assert client.delete(f"{API}/{ssy['id']}/transactions/{uuid.uuid4()}").status_code == 404
