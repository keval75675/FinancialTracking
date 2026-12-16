import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.models.investment_account import InvestmentAccount
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.services.financial_overview_service import FinancialOverviewService
from app.services.investment_overview_service import InvestmentOverviewService

API = "/financial-overview/investments"


# -----------------------------
# Helpers
# -----------------------------
def investments(client):
    response = client.get(API)
    assert response.status_code == 200, response.text
    return response.json()


def dec(value):
    return Decimal(value) if value is not None else None


def add_account(db_session, name, account_type, user_id=1):
    account = InvestmentAccount(id=uuid.uuid4(), name=name, account_type=account_type, user_id=user_id)
    db_session.add(account)
    db_session.commit()
    return account


def add_holding(db_session, account, investment_type, name, value, invested, units="10", category=None, sector=None, last_updated=None, user_id=1):
    """
    Funds / stocks are valued from the price of their master (market data):
    the master gets the price giving `value`, dated last_updated.
    """
    last_updated = last_updated if last_updated is not None else datetime.now()
    price = {}
    if investment_type in ("MF", "STOCK") and Decimal(units) > 0 and Decimal(value) > 0:
        price = {
            "last_price": Decimal(value) / Decimal(units),
            "last_price_date": last_updated.date(),
            "price_source": "AMFI" if investment_type == "MF" else "NSE",
        }
    investment = InvestmentMaster(
        id=uuid.uuid4(),
        investment_type=investment_type,
        code=name[:6].upper(),
        name=name,
        category=category,
        sector=sector,
        **price,
    )
    db_session.add(investment)
    db_session.flush()
    db_session.add(
        InvestmentHolding(
            id=uuid.uuid4(),
            investment_account_id=account.id,
            investment_id=investment.id,
            holding_type="CURRENT",
            units=Decimal(units),
            average_price=Decimal(invested) / Decimal(units) if Decimal(units) else Decimal("0"),
            current_price=Decimal(value) / Decimal(units) if Decimal(units) else Decimal("0"),
            invested_amount=Decimal(invested),
            current_value=Decimal(value),
            # as stored by the CAS import for stocks: the whole value
            profit_loss=Decimal(value) - Decimal(invested),
            profit_percentage=Decimal("0"),
            last_updated=last_updated,
            user_id=user_id,
        )
    )
    db_session.commit()


def create_fd(client, payload, **overrides):
    response = client.post("/fixed-deposits", json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture()
def portfolio(seed, db_session):
    """Funds with a cost, stocks from a CAS statement (no cost) and one with a cost."""
    demat = add_account(db_session, "Zerodha", "STOCK")
    folios = add_account(db_session, "MF Folios", "MF")
    add_holding(db_session, folios, "MF", "Parag Parikh Flexi Cap", "60000", "50000", category="Flexi Cap")
    add_holding(db_session, folios, "MF", "UTI Nifty Index", "30000", "32000", category="Index Fund")
    add_holding(db_session, demat, "STOCK", "Infosys", "40000", "0", sector="IT")
    add_holding(db_session, demat, "STOCK", "HDFC Bank", "20000", "16000", sector="Banking")
    # sold out / other user - left out
    add_holding(db_session, folios, "MF", "Old Fund", "0", "0", units="0")
    other = add_account(db_session, "Other demat", "STOCK", user_id=2)
    add_holding(db_session, other, "STOCK", "Other user stock", "99999", "1", user_id=2)
    return {"demat": demat, "folios": folios}


# -----------------------------
# Summary / allocation
# -----------------------------
def test_portfolio_value_invested_and_gain(client, portfolio):
    data = investments(client)
    summary = data["summary"]

    assert data["as_of"] == date.today().isoformat()
    assert dec(summary["total_value"]) == Decimal("150000.00")
    # Infosys has no purchase cost - counted in the value only
    assert dec(summary["total_invested"]) == Decimal("98000.00")
    assert dec(summary["total_gain"]) == Decimal("12000.00")
    assert dec(summary["gain_percentage"]) == Decimal("12.24")
    assert (summary["holdings_count"], summary["fixed_deposits_count"]) == (4, 0)
    assert (summary["without_cost_count"], dec(summary["without_cost_value"])) == (1, Decimal("40000.00"))


def test_allocation_by_type_account_category_and_sector(client, portfolio):
    data = investments(client)

    allocation = {x["asset"]: x for x in data["allocation"]}
    assert list(allocation) == ["MUTUAL_FUNDS", "STOCKS"]
    assert (dec(allocation["MUTUAL_FUNDS"]["amount"]), dec(allocation["MUTUAL_FUNDS"]["gain"])) == (Decimal("90000.00"), Decimal("8000.00"))
    assert dec(allocation["STOCKS"]["without_cost_value"]) == Decimal("40000.00")
    assert dec(allocation["STOCKS"]["share_percentage"]) == Decimal("40.00")

    assert [(x["account_name"], x["account_type"], dec(x["amount"])) for x in data["accounts"]] == [
        ("MF Folios", "MF", Decimal("90000.00")),
        ("Zerodha", "STOCK", Decimal("60000.00")),
    ]
    assert [(x["name"], dec(x["share_percentage"])) for x in data["fund_categories"]] == [
        ("Flexi Cap", Decimal("66.67")),
        ("Index Fund", Decimal("33.33")),
    ]
    assert [(x["name"], dec(x["amount"])) for x in data["stock_sectors"]] == [
        ("IT", Decimal("40000.00")),
        ("Banking", Decimal("20000.00")),
    ]


def test_holdings_movers_and_concentration(client, portfolio):
    data = investments(client)

    holdings = data["holdings"]
    assert [x["name"] for x in holdings] == ["Parag Parikh Flexi Cap", "Infosys", "UTI Nifty Index", "HDFC Bank"]
    flexi = holdings[0]
    assert (dec(flexi["invested_amount"]), dec(flexi["gain"]), dec(flexi["gain_percentage"]), dec(flexi["share_percentage"])) == (
        Decimal("50000.00"),
        Decimal("10000.00"),
        Decimal("20.00"),
        Decimal("40.00"),
    )
    assert (flexi["account_name"], flexi["category"], flexi["investment_type"]) == ("MF Folios", "Flexi Cap", "MF")

    # the stored profit of a CAS stock (its whole value) is never shown as a gain
    infosys = holdings[1]
    assert infosys["has_cost"] is False
    assert (infosys["invested_amount"], infosys["gain"], infosys["gain_percentage"]) == (None, None, None)

    assert [x["name"] for x in data["top_movers"]["gainers"]] == ["HDFC Bank", "Parag Parikh Flexi Cap"]
    assert [x["name"] for x in data["top_movers"]["losers"]] == ["UTI Nifty Index"]

    concentration = data["concentration"]
    assert (concentration["positions_count"], concentration["top_count"]) == (4, 4)
    assert dec(concentration["top_share_percentage"]) == Decimal("100.00")


def test_gold_and_saving_schemes_in_the_portfolio(client, db_session, portfolio):
    locker = add_account(db_session, "Home Locker", "GOLD")
    post_office = add_account(db_session, "Post Office", "SAVING_SCHEME")
    add_holding(db_session, locker, "GOLD", "24K Coins", "85000", "60000", units="10", category="Physical")
    add_holding(db_session, post_office, "SSY", "SSY - Aanya", "115000", "90000", units="1")
    add_holding(db_session, post_office, "NSC", "NSC 2023", "55000", "50000", units="1")

    data = investments(client)

    assert dec(data["summary"]["total_value"]) == Decimal("405000.00")
    allocation = {x["asset"]: x for x in data["allocation"]}
    assert list(allocation) == ["MUTUAL_FUNDS", "STOCKS", "GOLD", "SAVING_SCHEMES"]
    assert (dec(allocation["GOLD"]["amount"]), dec(allocation["GOLD"]["gain"])) == (Decimal("85000.00"), Decimal("25000.00"))
    assert (dec(allocation["SAVING_SCHEMES"]["amount"]), allocation["SAVING_SCHEMES"]["count"]) == (Decimal("170000.00"), 2)

    types = [(x["name"], dec(x["amount"])) for x in data["investment_types"]]
    assert types == [
        ("Sukanya Samriddhi Yojana", Decimal("115000.00")),
        ("Mutual Fund", Decimal("90000.00")),
        ("Gold", Decimal("85000.00")),
        ("Stock", Decimal("60000.00")),
        ("National Savings Certificate", Decimal("55000.00")),
    ]
    accounts = {x["account_name"]: (x["account_type"], dec(x["amount"])) for x in data["accounts"]}
    assert accounts["Home Locker"] == ("GOLD", Decimal("85000.00"))
    assert accounts["Post Office"] == ("SAVING_SCHEME", Decimal("170000.00"))

    ssy = next(x for x in data["holdings"] if x["investment_type"] == "SSY")
    assert (ssy["type_label"], ssy["valuation_mode"], ssy["asset"]) == ("Sukanya Samriddhi Yojana", "VALUE", "SAVING_SCHEMES")


def test_empty_portfolio(client, seed):
    data = investments(client)

    assert dec(data["summary"]["total_value"]) == Decimal("0")
    assert data["summary"]["gain_percentage"] is None
    assert data["allocation"] == data["accounts"] == data["holdings"] == []
    assert data["fund_categories"] == data["stock_sectors"] == data["investment_types"] == []
    assert data["top_movers"] == {"gainers": [], "losers": []}
    assert data["prices_as_of"] is None
    assert data["fixed_deposits"]["active_count"] == 0
    assert data["fixed_deposits"]["deposits"] == []
    assert len(data["fixed_deposits"]["ladder"]["months"]) == 12


# -----------------------------
# Fixed deposits
# -----------------------------
def test_fixed_deposits_are_part_of_the_portfolio(client, seed, fd_payload):
    start = date.today() - timedelta(days=100)
    cumulative = create_fd(client, fd_payload, start_date=start.isoformat())
    payout = create_fd(client, fd_payload, name="Payout FD", fd_number="FD-2", interest_payout="QUARTERLY", start_date=start.isoformat())

    data = investments(client)
    summary = data["summary"]
    fds = data["fixed_deposits"]

    total_value = Decimal(cumulative["current_value"]) + Decimal(payout["current_value"])
    assert dec(summary["total_value"]) == total_value
    assert dec(summary["total_invested"]) == Decimal("200000.00")
    # a payout FD stays at its principal - its interest is paid out
    assert dec(payout["current_value"]) == Decimal("100000.00")
    assert dec(summary["total_gain"]) == Decimal(cumulative["current_value"]) - Decimal("100000")

    assert fds["active_count"] == 2
    assert dec(fds["total_principal"]) == Decimal("200000.00")
    assert dec(fds["average_interest_rate"]) == Decimal("7.50")
    lines = {x["name"]: x for x in fds["deposits"]}
    assert dec(lines["SBI 1 Year FD"]["interest_earned"]) == Decimal(cumulative["current_value"]) - Decimal("100000")
    assert dec(lines["Payout FD"]["interest_earned"]) > 0
    for line in lines.values():
        assert dec(line["interest_earned"]) + dec(line["interest_to_earn"]) == dec(line["total_interest"])
    assert dec(fds["total_maturity_amount"]) == Decimal(cumulative["maturity_amount"]) + Decimal("100000")

    # both mature in the same month, within the ladder
    month = next(x for x in fds["ladder"]["months"] if x["count"])
    assert month["count"] == 2
    assert month["key"] == cumulative["maturity_date"][:7]

    assert [(x["account_name"], x["account_type"]) for x in data["accounts"]] == [("SBI FD Account", "FD")]
    assert [x["asset"] for x in data["allocation"]] == ["FIXED_DEPOSITS"]


def test_closed_fds_are_left_out(client, seed, fd_payload):
    fd = create_fd(client, fd_payload)
    response = client.put(f"/fixed-deposits/{fd['id']}/status", json={"status": "CLOSED", "closed_date": "2025-06-30", "closed_amount": "101000"})
    assert response.status_code == 200, response.text

    data = investments(client)
    assert data["fixed_deposits"]["active_count"] == 0
    assert dec(data["summary"]["total_value"]) == Decimal("0")


def test_fd_ladder_and_flags_as_of_today(client, db_session, seed, fd_payload):
    # matures on 15 Jan 2026
    create_fd(client, fd_payload)

    soon = InvestmentOverviewService.get_investments(db_session, 1, today=date(2025, 12, 20))["fixed_deposits"]
    assert soon["maturing_soon_count"] == 1
    assert soon["ladder"]["months"][0]["label"] == "Dec 2025"
    assert [x["label"] for x in soon["ladder"]["months"] if x["count"]] == ["Jan 2026"]

    early = InvestmentOverviewService.get_investments(db_session, 1, today=date(2025, 1, 15))["fixed_deposits"]
    # Jan 2025 + 11 months - January 2026 is later
    assert early["ladder"]["later"]["count"] == 1
    assert early["deposits"][0]["interest_earned"] == Decimal("0.00")

    overdue = InvestmentOverviewService.get_investments(db_session, 1, today=date(2026, 2, 1))["fixed_deposits"]
    assert overdue["overdue_count"] == 1
    assert overdue["ladder"]["overdue"]["count"] == 1
    assert overdue["deposits"][0]["interest_to_earn"] == Decimal("0.00")


# -----------------------------
# Prices / consistency
# -----------------------------
def test_prices_as_of_and_stale_holdings(db_session, portfolio):
    folios = portfolio["folios"]
    add_holding(db_session, folios, "MF", "Stale Fund", "1000", "900", last_updated=datetime(2025, 1, 1))

    data = InvestmentOverviewService.get_investments(db_session, 1, today=date.today())
    assert data["prices_as_of"] == date(2025, 1, 1)
    assert data["stale_count"] == 1
    assert next(x for x in data["holdings"] if x["name"] == "Stale Fund")["is_stale"] is True


def test_total_matches_the_investments_of_the_net_worth(client, db_session, portfolio, fd_payload):
    create_fd(client, fd_payload, start_date=(date.today() - timedelta(days=30)).isoformat())
    add_holding(db_session, portfolio["demat"], "GOLD", "Gold ETF", "5000", "4000")

    data = investments(client)
    overview = client.get("/financial-overview").json()
    invested_components = [
        Decimal(x["amount"])
        for x in overview["net_worth"]["components"]
        if x["component"] != "BANK_ACCOUNTS"
    ]
    assert dec(data["summary"]["total_value"]) == sum(invested_components)
    assert [x["asset"] for x in data["allocation"]] == ["MUTUAL_FUNDS", "STOCKS", "FIXED_DEPOSITS", "GOLD"]
    # same source as the overview
    assert data["fixed_deposits"]["active_count"] == len(FinancialOverviewService.get_active_fixed_deposits(db_session, 1, date.today()))
