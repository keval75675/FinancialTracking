"""
Holdings API: MARKET types (units x prices - gold grams) and VALUE types
(invested amount / current value as per the passbook - SSY, NSC ...),
stored the same way (VALUE: units = 1), the type details of every holding
and the checks of the account / investment.
"""
import uuid
from datetime import date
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


def create(client, payload, expected=200, **overrides):
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == expected, response.text
    return response.json()


def listed(client, **params):
    response = client.get(API, params=params)
    assert response.status_code == 200, response.text
    return {x["investment_name"]: x for x in response.json()}


@pytest.fixture()
def setup(seed, db_session):
    return {
        "locker": add_account(db_session, "Home Locker", "GOLD"),
        "post_office": add_account(db_session, "Post Office", "SAVING_SCHEME"),
        "folios": add_account(db_session, "MF Folios", "MF"),
        "other_account": add_account(db_session, "Other locker", "GOLD", user_id=2),
        "gold": add_master(db_session, "GOLD", "GOLD24K", "24K Coins"),
        "ssy": add_master(db_session, "SSY", "SSY-AANYA", "SSY - Aanya"),
        "fund": add_master(db_session, "MF", "119551", "Parag Parikh Flexi Cap", user_id=None),
        "legacy": add_master(db_session, "ETF", "GOLDBEES", "Gold BeES", user_id=None),
        "other_private": add_master(db_session, "SSY", "SSY-OTHER", "SSY - Other user", user_id=2),
    }


@pytest.fixture()
def gold_payload(setup):
    """10 g bought at 6,000 / g, rate today 8,500 / g."""
    return {
        "investment_account_id": setup["locker"],
        "investment_id": setup["gold"],
        "units": "10",
        "average_price": "6000",
        "current_price": "8500",
    }


@pytest.fixture()
def ssy_payload(setup):
    return {
        "investment_account_id": setup["post_office"],
        "investment_id": setup["ssy"],
        "invested_amount": "900000",
        "current_value": "1150000.456",
        "remarks": "  Passbook Mar 2025 ",
    }


# -----------------------------
# MARKET types (units x prices)
# -----------------------------
def test_create_gold_holding(client, gold_payload):
    holding = create(client, gold_payload)

    assert (D(holding["units"]), D(holding["average_price"]), D(holding["current_price"])) == (D("10"), D("6000"), D("8500"))
    assert (D(holding["invested_amount"]), D(holding["current_value"]), D(holding["profit_loss"])) == (D("60000"), D("85000"), D("25000"))
    assert D(holding["profit_percentage"]).quantize(D("0.01")) == D("41.67")
    assert holding["last_updated"] is not None


def test_gold_holding_is_listed_with_its_type(client, gold_payload):
    create(client, gold_payload)

    gold = listed(client)["24K Coins"]
    assert (gold["investment_type"], gold["type_label"], gold["valuation_mode"]) == ("GOLD", "Gold", "MARKET")
    assert (gold["net_worth_component"], gold["allows_payments"], gold["payments_count"]) == ("GOLD", True, 0)
    assert gold["account_name"] == "Home Locker"


# -----------------------------
# MF / STOCK - priced from the investment master (market data)
# -----------------------------
def set_master_price(db_session, master_id, price, day=date(2025, 6, 13), previous_close=None, source="AMFI"):
    master = db_session.get(InvestmentMaster, uuid.UUID(master_id))
    master.last_price = D(price)
    master.last_price_date = day
    master.previous_close = D(previous_close) if previous_close else None
    master.price_source = source
    db_session.commit()


@pytest.fixture()
def fund_payload(setup):
    return {
        "investment_account_id": setup["folios"],
        "investment_id": setup["fund"],
        "units": "100.5",
        "average_price": "50",
    }


def test_fund_holding_is_valued_at_the_master_price(client, setup, fund_payload, db_session):
    set_master_price(db_session, setup["fund"], "60", previous_close="59.5")

    holding = create(client, fund_payload)

    assert D(holding["current_price"]) == D("60")
    assert (D(holding["invested_amount"]), D(holding["current_value"]), D(holding["profit_loss"])) == (D("5025"), D("6030"), D("1005"))
    assert D(holding["profit_percentage"]) == D("20.00")
    assert holding["price_date"] == "2025-06-13"
    assert holding["price_source"] == "AMFI"
    # 100.5 units x (60 - 59.5)
    assert D(holding["day_change"]) == D("50.25")
    assert D(holding["day_change_percentage"]) == D("0.84")
    assert (holding["has_price"], holding["priced_by_market_data"]) == (True, True)

    fund = listed(client)["Parag Parikh Flexi Cap"]
    assert (fund["type_label"], fund["net_worth_component"], fund["allows_payments"]) == ("Mutual Fund", "MUTUAL_FUNDS", False)
    assert D(fund["current_value"]) == D("6030")


def test_fund_holding_stores_no_price(client, setup, fund_payload, db_session):
    """A current_price sent (older screens) is not stored - the master's is used."""
    set_master_price(db_session, setup["fund"], "60")

    holding = create(client, fund_payload, current_price="999")

    stored = db_session.get(InvestmentHolding, uuid.UUID(holding["id"]))
    db_session.refresh(stored)
    assert (stored.current_price, stored.current_value, stored.profit_loss, stored.profit_percentage) == (None, None, None, None)
    assert stored.invested_amount == D("5025")
    assert D(holding["current_price"]) == D("60")


def test_new_master_price_values_every_holding(client, setup, fund_payload, db_session):
    holding = create(client, fund_payload)
    set_master_price(db_session, setup["fund"], "70", day=date(2025, 6, 16))

    fund = listed(client)["Parag Parikh Flexi Cap"]
    assert D(fund["current_value"]) == D("7035")
    assert fund["price_date"] == "2025-06-16"
    assert client.get(f"{API}/{holding['id']}").json()["current_value"] in ("7035.00", "7035")


def test_fund_without_a_price_is_worth_nothing(client, setup, fund_payload):
    holding = create(client, fund_payload)

    assert (D(holding["current_price"]), D(holding["current_value"])) == (D("0"), D("0"))
    assert D(holding["profit_loss"]) == D("-5025")
    assert holding["has_price"] is False
    assert holding["price_date"] is None
    assert holding["day_change"] is None


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"units": None}, "Units and average price are required."),
        ({"average_price": None}, "Units and average price are required."),
        ({"units": "0"}, "Units must be greater than zero."),
        ({"invested_amount": "5000"}, "units x the price of the investment"),
        ({"current_value": "6000"}, "units x the price of the investment"),
    ],
)
def test_fund_holding_fields(client, fund_payload, overrides, message):
    response = client.post(API, json={**fund_payload, **overrides})
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_fund_holding_update_keeps_the_master_price(client, setup, fund_payload, db_session):
    set_master_price(db_session, setup["fund"], "60")
    holding = create(client, fund_payload)

    response = client.put(f"{API}/{holding['id']}", json={**fund_payload, "units": "200", "current_price": "1"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert (D(body["units"]), D(body["current_price"]), D(body["current_value"])) == (D("200"), D("60"), D("12000"))
    assert D(body["invested_amount"]) == D("10000")


def test_other_types_keep_their_price_on_the_holding(client, gold_payload, db_session):
    holding = create(client, gold_payload)
    assert holding["priced_by_market_data"] is False
    assert holding["price_source"] is None
    assert holding["price_date"] == holding["last_updated"][:10]
    stored = db_session.get(InvestmentHolding, uuid.UUID(holding["id"]))
    assert stored.current_price == D("8500")


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"units": None}, "Units, average price and current price are required."),
        ({"current_price": None}, "Units, average price and current price are required."),
        ({"units": "0"}, "Units must be greater than zero."),
        ({"invested_amount": "60000"}, "calculated from units and prices for Gold"),
    ],
)
def test_gold_holding_needs_units_and_prices(client, gold_payload, overrides, message):
    response = client.post(API, json={**gold_payload, **overrides})
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_negative_units_or_prices_are_refused(client, gold_payload):
    assert client.post(API, json={**gold_payload, "units": "-1"}).status_code == 422
    assert client.post(API, json={**gold_payload, "current_price": "-1"}).status_code == 422


def test_type_outside_the_list_is_valued_with_units(client, setup):
    holding = create(client, {
        "investment_account_id": setup["locker"],
        "investment_id": setup["legacy"],
        "units": "50",
        "average_price": "55",
        "current_price": "70",
    })
    assert D(holding["current_value"]) == D("3500")
    legacy = listed(client)["Gold BeES"]
    assert (legacy["type_label"], legacy["net_worth_component"]) == ("ETF", "OTHER_INVESTMENTS")


# -----------------------------
# VALUE types (amounts)
# -----------------------------
def test_create_ssy_holding_from_amounts(client, ssy_payload):
    holding = create(client, ssy_payload)

    # stored as 1 unit: average price = invested, current price = value
    assert (D(holding["units"]), D(holding["average_price"]), D(holding["current_price"])) == (D("1"), D("900000.00"), D("1150000.46"))
    assert (D(holding["invested_amount"]), D(holding["current_value"]), D(holding["profit_loss"])) == (D("900000.00"), D("1150000.46"), D("250000.46"))
    assert holding["remarks"] == "Passbook Mar 2025"

    ssy = listed(client)["SSY - Aanya"]
    assert (ssy["type_label"], ssy["valuation_mode"], ssy["net_worth_component"]) == ("Sukanya Samriddhi Yojana", "VALUE", "SAVING_SCHEMES")


def test_ssy_holding_can_start_at_zero(client, ssy_payload):
    """Opened now - the deposits are recorded as payments."""
    holding = create(client, ssy_payload, invested_amount="0", current_value="0")
    assert D(holding["current_value"]) == D("0")


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"current_value": None}, "Invested amount and current value are required for Sukanya Samriddhi Yojana."),
        ({"invested_amount": None}, "Invested amount and current value are required"),
        ({"units": "1"}, "is entered as amounts - send invested_amount and current_value"),
        ({"current_price": "1000"}, "is entered as amounts"),
    ],
)
def test_ssy_holding_needs_amounts(client, ssy_payload, overrides, message):
    response = client.post(API, json={**ssy_payload, **overrides})
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_update_ssy_value_from_the_passbook(client, ssy_payload):
    holding = create(client, ssy_payload)
    response = client.put(f"{API}/{holding['id']}", json={**ssy_payload, "current_value": "1240000"})
    assert response.status_code == 200, response.text

    updated = response.json()
    assert (D(updated["invested_amount"]), D(updated["current_value"]), D(updated["units"])) == (D("900000.00"), D("1240000.00"), D("1"))


def test_update_checks_the_amounts_of_the_type(client, gold_payload):
    holding = create(client, gold_payload)
    response = client.put(f"{API}/{holding['id']}", json={**gold_payload, "units": None, "current_value": "1"})
    assert response.status_code == 400


# -----------------------------
# Account / investment / duplicates
# -----------------------------
def test_account_of_another_user_is_refused(client, setup, gold_payload):
    response = client.post(API, json={**gold_payload, "investment_account_id": setup["other_account"]})
    assert response.status_code == 400
    assert response.json()["detail"] == "Investment account not found."


def test_private_investment_of_another_user_is_refused(client, setup, ssy_payload):
    response = client.post(API, json={**ssy_payload, "investment_id": setup["other_private"]})
    assert response.status_code == 400
    assert response.json()["detail"] == "Investment not found."


def test_duplicate_holding(client, gold_payload):
    create(client, gold_payload)
    response = client.post(API, json=gold_payload)
    assert response.status_code == 400
    assert response.json()["detail"] == "Holding already exists."


def test_filter_by_type(client, gold_payload, ssy_payload):
    create(client, gold_payload)
    create(client, ssy_payload)
    assert list(listed(client, investment_type="SSY")) == ["SSY - Aanya"]


# -----------------------------
# Delete
# -----------------------------
def test_delete_holding_removes_its_payments_only(client, db_session, setup, ssy_payload):
    holding = create(client, ssy_payload)
    payment = client.post(f"{API}/{holding['id']}/transactions", json={"transaction_date": "2025-04-04", "transaction_type": "DEPOSIT", "amount": "150000"})
    assert payment.status_code == 200, payment.text
    # an imported row of the same account / investment
    db_session.add(InvestmentTransaction(
        id=uuid.uuid4(),
        investment_account_id=uuid.UUID(setup["post_office"]),
        investment_id=uuid.UUID(setup["ssy"]),
        transaction_date=date(2024, 4, 4),
        transaction_type="SIP",
        units=0,
        price=0,
        amount=D("1"),
        user_id=1,
    ))
    db_session.commit()

    response = client.delete(f"{API}/{holding['id']}")
    assert response.status_code == 200, response.text

    assert client.get(f"{API}/{holding['id']}").status_code == 404
    remaining = db_session.query(InvestmentTransaction).all()
    assert [x.transaction_type for x in remaining] == ["SIP"]


def test_other_users_holding_is_not_found(client, db_session, setup, gold_payload):
    holding = create(client, gold_payload)
    db_session.query(InvestmentHolding).update({"user_id": 2})
    db_session.commit()
    assert client.get(f"{API}/{holding['id']}").status_code == 404
    assert client.delete(f"{API}/{holding['id']}").status_code == 404
