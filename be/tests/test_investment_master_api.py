"""
Investments (master): static types, the fields each type needs, and
investments private to the user (user_id set) next to the shared ones
(user_id empty - CAS import / existing rows).
"""
import uuid

import pytest

from app.models.investment_master import InvestmentMaster

API = "/investments"


# -----------------------------
# Helpers / fixtures
# -----------------------------
def create(client, payload, expected=200, **overrides):
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == expected, response.text
    return response.json()


def add_master(db_session, investment_type, code, name, user_id=None, **values):
    item = InvestmentMaster(
        id=uuid.uuid4(),
        investment_type=investment_type,
        code=code,
        name=name,
        user_id=user_id,
        **values,
    )
    db_session.add(item)
    db_session.commit()
    return item


@pytest.fixture()
def gold_payload():
    return {
        "investment_type": "GOLD",
        "code": "GOLD24K",
        "name": "24K Coins",
        "category": "Physical",
    }


@pytest.fixture()
def ssy_payload():
    return {
        "investment_type": "SSY",
        "code": "SSY-AANYA",
        "name": "SSY - Aanya",
    }


@pytest.fixture()
def others(seed, db_session):
    """A shared fund (CAS import) and a private investment of the other user."""
    shared = add_master(db_session, "MF", "119551", "Parag Parikh Flexi Cap", amc_name="PPFAS")
    private = add_master(db_session, "SSY", "SSY-OTHER", "SSY - Other user", user_id=2)
    return {"shared": str(shared.id), "private": str(private.id)}


# -----------------------------
# Create
# -----------------------------
def test_create_gold_and_ssy(client, seed, gold_payload, ssy_payload):
    gold = create(client, gold_payload)
    ssy = create(client, ssy_payload)

    assert (gold["investment_type"], gold["code"], gold["category"], gold["currency"]) == ("GOLD", "GOLD24K", "Physical", "INR")
    # private to the user who created them
    assert gold["user_id"] == ssy["user_id"] == 1


@pytest.mark.parametrize("investment_type", ["MF", "STOCK", "GOLD", "NPS", "SSY", "NSC", "KVP", "SCSS", "PO_RD", "LIC", "OTHER"])
def test_every_static_type_can_be_created(client, seed, investment_type):
    create(
        client,
        {"investment_type": investment_type, "code": f"C-{investment_type}", "name": investment_type},
        amc_name="AMC",
        exchange="NSE",
    )


def test_unknown_type_is_refused(client, seed, gold_payload):
    response = client.post(API, json={**gold_payload, "investment_type": "CRYPTO"})
    assert response.status_code == 422
    assert "investment_type must be one of" in response.text


@pytest.mark.parametrize(
    "payload, message",
    [
        ({"investment_type": "MF", "code": "1", "name": "Fund"}, "AMC name is required for mutual funds"),
        ({"investment_type": "MF", "code": "1", "name": "Fund", "amc_name": "  "}, "AMC name is required for mutual funds"),
        ({"investment_type": "STOCK", "code": "INFY", "name": "Infosys", "exchange": ""}, "Exchange is required for stocks"),
        ({"investment_type": "GOLD", "code": "  ", "name": "Coins"}, "Code is required"),
        ({"investment_type": "GOLD", "code": "G1", "name": ""}, "Name is required"),
    ],
)
def test_fields_required_by_the_type(client, seed, payload, message):
    response = client.post(API, json=payload)
    assert response.status_code == 422
    assert message in response.text


def test_text_is_trimmed_and_blank_optional_fields_are_empty(client, seed, gold_payload):
    item = create(client, gold_payload, code=" GOLD22K ", name=" 22K Jewellery ", amc_name="", exchange="", currency="")
    assert (item["code"], item["name"], item["amc_name"], item["exchange"], item["currency"]) == ("GOLD22K", "22K Jewellery", None, None, "INR")


def test_duplicate_code_of_the_same_type(client, seed, gold_payload):
    create(client, gold_payload)
    response = client.post(API, json={**gold_payload, "code": "gold24k", "name": "Other"})
    assert response.status_code == 400
    assert response.json()["detail"] == "gold24k already exists."
    # same code, other type - fine
    create(client, gold_payload, investment_type="OTHER")


def test_duplicate_of_a_shared_investment(client, others):
    response = client.post(API, json={"investment_type": "MF", "code": "119551", "name": "Copy", "amc_name": "PPFAS"})
    assert response.status_code == 400


def test_code_of_another_users_private_investment_is_free(client, others):
    create(client, {"investment_type": "SSY", "code": "SSY-OTHER", "name": "My SSY"})


# -----------------------------
# Read
# -----------------------------
def test_list_shared_and_own_only(client, others, gold_payload, ssy_payload):
    create(client, gold_payload)
    create(client, ssy_payload)

    response = client.get(API)
    assert response.status_code == 200, response.text
    # by type, then name - never the other user's private investment
    assert [(x["investment_type"], x["name"]) for x in response.json()] == [
        ("GOLD", "24K Coins"),
        ("MF", "Parag Parikh Flexi Cap"),
        ("SSY", "SSY - Aanya"),
    ]

    gold_only = client.get(API, params={"investment_type": "GOLD"}).json()
    assert [x["code"] for x in gold_only] == ["GOLD24K"]


def test_get_by_id(client, others):
    assert client.get(f"{API}/{others['shared']}").status_code == 200
    assert client.get(f"{API}/{others['private']}").status_code == 404


def test_stored_rows_are_read_as_they_are(client, seed, db_session):
    """A stock imported without an exchange and a type outside the list."""
    add_master(db_session, "STOCK", "INE009A01021", "Infosys")
    add_master(db_session, "ETF", "GOLDBEES", "Gold BeES")
    assert [x["investment_type"] for x in client.get(API).json()] == ["ETF", "STOCK"]


# -----------------------------
# Update / Delete
# -----------------------------
def test_update_own_investment(client, seed, gold_payload):
    gold = create(client, gold_payload)
    response = client.put(f"{API}/{gold['id']}", json={**gold_payload, "name": "24K Coins (locker)", "category": "Coins"})
    assert response.status_code == 200, response.text
    assert (response.json()["name"], response.json()["category"], response.json()["user_id"]) == ("24K Coins (locker)", "Coins", 1)


def test_update_checks_duplicates_and_type(client, seed, gold_payload):
    create(client, gold_payload)
    other = create(client, gold_payload, code="SGB-2021", name="SGB 2021 V")

    response = client.put(f"{API}/{other['id']}", json={**gold_payload, "name": "SGB"})
    assert response.status_code == 400
    response = client.put(f"{API}/{other['id']}", json={**gold_payload, "investment_type": "BOND"})
    assert response.status_code == 422


def test_other_users_private_investment_cannot_be_changed(client, others, ssy_payload):
    assert client.put(f"{API}/{others['private']}", json=ssy_payload).status_code == 404
    assert client.delete(f"{API}/{others['private']}").status_code == 404


def test_delete_own_investment(client, seed, gold_payload):
    gold = create(client, gold_payload)
    response = client.delete(f"{API}/{gold['id']}")
    assert response.status_code == 200, response.text
    assert client.get(f"{API}/{gold['id']}").status_code == 404


# -----------------------------
# Shared investments - admin only (app/dependencies.py: ADMIN_USER_IDS)
# -----------------------------
@pytest.fixture()
def not_admin(monkeypatch):
    """Admins configured - the signed in user (1) is not one of them."""
    monkeypatch.setenv("ADMIN_USER_IDS", "99")


@pytest.fixture()
def admin(monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS", "99, 1")


def fund_payload(**overrides):
    return {
        "investment_type": "MF",
        "code": "119551",
        "name": "Parag Parikh Flexi Cap - Direct Growth",
        "amc_name": "PPFAS",
        **overrides,
    }


def test_shared_investment_cannot_be_changed_by_a_user(client, others, not_admin, db_session):
    response = client.put(f"{API}/{others['shared']}", json=fund_payload(name="Renamed"))
    assert response.status_code == 403
    assert response.json()["detail"] == "Shared investments can only be changed by an admin."

    response = client.delete(f"{API}/{others['shared']}")
    assert response.status_code == 403

    db_session.expire_all()
    shared = db_session.get(InvestmentMaster, uuid.UUID(others["shared"]))
    assert shared.name == "Parag Parikh Flexi Cap"


def test_shared_investment_is_changed_by_an_admin(client, others, admin):
    response = client.put(f"{API}/{others['shared']}", json=fund_payload(name="Renamed"))
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Renamed"

    assert client.delete(f"{API}/{others['shared']}").status_code == 200
    assert client.get(f"{API}/{others['shared']}").status_code == 404


def test_everyone_is_an_admin_while_admins_are_not_configured(client, others, monkeypatch):
    monkeypatch.delenv("ADMIN_USER_IDS", raising=False)
    response = client.put(f"{API}/{others['shared']}", json=fund_payload(name="Renamed"))
    assert response.status_code == 200, response.text


def test_own_investment_needs_no_admin(client, seed, gold_payload, not_admin):
    gold = create(client, gold_payload)
    response = client.put(f"{API}/{gold['id']}", json={**gold_payload, "name": "24K Bars"})
    assert response.status_code == 200, response.text
    assert client.delete(f"{API}/{gold['id']}").status_code == 200


# -----------------------------
# Delete - never while used
# -----------------------------
def add_holding_of(db_session, seed, investment_id, user_id=1):
    from decimal import Decimal

    from app.models.investment_account import InvestmentAccount
    from app.models.investment_holding import InvestmentHolding

    account = InvestmentAccount(id=uuid.uuid4(), name=f"Demat {uuid.uuid4().hex[:6]}", account_type="STOCK", user_id=user_id)
    db_session.add(account)
    db_session.flush()
    holding = InvestmentHolding(
        id=uuid.uuid4(),
        investment_account_id=account.id,
        investment_id=uuid.UUID(str(investment_id)),
        units=Decimal("10"),
        average_price=Decimal("100"),
        current_price=Decimal("120"),
        user_id=user_id,
    )
    db_session.add(holding)
    db_session.commit()
    return account, holding


def test_investment_with_holdings_is_not_deleted(client, seed, gold_payload, db_session):
    gold = create(client, gold_payload)
    add_holding_of(db_session, seed, gold["id"])

    response = client.delete(f"{API}/{gold['id']}")

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "24K Coins is used by 1 holding(s) and 0 transaction(s) - mark it inactive instead."
    )
    assert client.get(f"{API}/{gold['id']}").status_code == 200


def test_shared_investment_held_by_another_user_is_not_deleted(client, others, db_session, seed):
    """Usage of every user counts - the admin would break their holdings."""
    add_holding_of(db_session, seed, others["shared"], user_id=2)
    response = client.delete(f"{API}/{others['shared']}")
    assert response.status_code == 400
    assert "1 holding(s)" in response.json()["detail"]


def test_investment_with_transactions_is_not_deleted(client, seed, gold_payload, db_session):
    from datetime import date
    from decimal import Decimal

    from app.models.investment_transaction import InvestmentTransaction

    gold = create(client, gold_payload)
    account, holding = add_holding_of(db_session, seed, gold["id"])
    db_session.delete(holding)
    db_session.add(
        InvestmentTransaction(
            id=uuid.uuid4(),
            investment_account_id=account.id,
            investment_id=uuid.UUID(gold["id"]),
            transaction_date=date(2025, 1, 10),
            transaction_type="BUY",
            units=Decimal("1"),
            price=Decimal("7000"),
            amount=Decimal("7000"),
            import_source="CAS",
            user_id=1,
        )
    )
    db_session.commit()

    response = client.delete(f"{API}/{gold['id']}")

    assert response.status_code == 400
    assert "0 holding(s) and 1 transaction(s)" in response.json()["detail"]


def test_delete_removes_the_price_history(client, others, db_session):
    from datetime import date
    from decimal import Decimal

    from app.models.market_data import InvestmentPriceHistory

    shared_id = uuid.UUID(others["shared"])
    db_session.add_all([
        InvestmentPriceHistory(investment_id=shared_id, market="NAV", price_date=date(2025, 1, d), close=Decimal("80.5"), source="AMFI")
        for d in (1, 2)
    ])
    db_session.commit()

    assert client.delete(f"{API}/{others['shared']}").status_code == 200

    db_session.expire_all()
    assert db_session.query(InvestmentPriceHistory).count() == 0


# -----------------------------
# Market data fields - read only
# -----------------------------
def test_response_has_the_market_data_fields(client, others, db_session):
    from datetime import date
    from decimal import Decimal

    shared = db_session.get(InvestmentMaster, uuid.UUID(others["shared"]))
    shared.amfi_code = "122639"
    shared.plan_type = "DIRECT"
    shared.option_type = "GROWTH"
    shared.data_source = "AMFI"
    shared.last_price = Decimal("85.1234")
    shared.last_price_date = date(2025, 6, 13)
    shared.previous_close = Decimal("84.9")
    shared.price_source = "AMFI"
    db_session.commit()

    body = client.get(f"{API}/{others['shared']}").json()

    assert body["amfi_code"] == "122639"
    assert body["plan_type"] == "DIRECT"
    assert body["option_type"] == "GROWTH"
    assert body["data_source"] == "AMFI"
    assert Decimal(str(body["last_price"])) == Decimal("85.1234")
    assert body["last_price_date"] == "2025-06-13"
    assert Decimal(str(body["previous_close"])) == Decimal("84.9")
    assert body["price_source"] == "AMFI"
    assert body["nse_symbol"] is None
    assert body["history_from"] is None


def test_created_investment_is_manual_without_a_price(client, seed, gold_payload):
    gold = create(client, gold_payload)
    assert gold["data_source"] == "MANUAL"
    assert gold["last_price"] is None
    assert gold["last_price_date"] is None


def test_market_data_fields_cannot_be_set_from_the_screens(client, seed, db_session):
    """Not part of the create / update body - sent values are ignored."""
    sent = {
        "data_source": "AMFI",
        "amfi_code": "999999",
        "last_price": "123.45",
        "last_price_date": "2025-01-01",
        "price_source": "AMFI",
        "nse_symbol": "FAKE",
    }
    fund = create(client, fund_payload(code="MYFUND"), **sent)
    assert fund["data_source"] == "MANUAL"
    assert fund["amfi_code"] is None
    assert fund["last_price"] is None
    assert fund["nse_symbol"] is None

    response = client.put(f"{API}/{fund['id']}", json={**fund_payload(code="MYFUND"), **sent})
    assert response.status_code == 200, response.text
    stored = db_session.get(InvestmentMaster, uuid.UUID(fund["id"]))
    db_session.refresh(stored)
    assert stored.data_source == "MANUAL"
    assert stored.last_price is None
