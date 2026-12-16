import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.models.fixed_deposit import FixedDeposit
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.models import Account, Transaction
from app.services.financial_overview_service import FinancialOverviewService
from app.services.fixed_deposit_service import FixedDepositService
from app.utils.report_period import financial_year_start

API = "/financial-overview"


# -----------------------------
# Helpers
# -----------------------------
def overview(client):
    response = client.get(API)
    assert response.status_code == 200, response.text
    return response.json()


def add_txn(db_session, txn_date, amount, category_id, user_id=1, account_id=1):
    db_session.add(
        Transaction(
            txn_date=txn_date,
            description="test",
            amount=Decimal(str(amount)),
            category_id=category_id,
            account_id=account_id,
            user_id=user_id,
        )
    )
    db_session.commit()


def add_holding(db_session, seed, investment_type, current_value, units="10", last_updated=None, user_id=1, name=None):
    """
    Funds / stocks are valued from the price of their master (market data):
    the master gets the price giving current_value, dated last_updated.
    """
    last_updated = last_updated if last_updated is not None else datetime.now()
    investment = InvestmentMaster(
        id=uuid.uuid4(),
        investment_type=investment_type,
        code=f"CODE-{uuid.uuid4().hex[:6]}",
        name=name or f"{investment_type} holding",
        **master_price(investment_type, current_value, units, last_updated),
    )
    db_session.add(investment)
    db_session.flush()
    holding = InvestmentHolding(
        id=uuid.uuid4(),
        investment_account_id=uuid.UUID(seed["account_id"] if user_id == 1 else seed["other_account_id"]),
        investment_id=investment.id,
        holding_type="CURRENT",
        units=Decimal(units),
        average_price=Decimal("1"),
        current_price=Decimal("1"),
        invested_amount=Decimal(current_value),
        current_value=Decimal(current_value),
        profit_loss=Decimal("0"),
        profit_percentage=Decimal("0"),
        last_updated=last_updated,
        user_id=user_id,
    )
    db_session.add(holding)
    db_session.commit()
    return holding


def master_price(investment_type, value, units, day) -> dict:
    """Latest price of a fund / stock master worth `value` for `units`."""
    if investment_type not in ("MF", "STOCK") or Decimal(units) <= 0 or Decimal(value) <= 0:
        return {}
    return {
        "last_price": Decimal(value) / Decimal(units),
        "last_price_date": day.date(),
        "price_source": "AMFI" if investment_type == "MF" else "NSE",
        "exchange": "NSE" if investment_type == "STOCK" else None,
    }


def create(client, url, payload, **overrides):
    response = client.post(url, json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def components_of(data):
    return {x["component"]: Decimal(x["amount"]) for x in data["net_worth"]["components"]}


def components_of_service(data):
    return {x["component"]: x["amount"] for x in data["net_worth"]["components"]}


def types_of(items):
    return [x["type"] for x in items]


@pytest.fixture()
def accounts(seed, db_session):
    """HDFC Savings 10,000 (seed) + Cash 500 + a credit card kept as an account (-2,000)."""
    db_session.add_all([
        Account(id=2, name="Cash", user_id=1, opening_balance=0, current_balance=Decimal("500")),
        Account(id=3, name="Credit Card", user_id=1, opening_balance=0, current_balance=Decimal("-2000")),
        Account(id=4, name="Other user bank", user_id=2, opening_balance=0, current_balance=Decimal("99999")),
    ])
    db_session.commit()


@pytest.fixture()
def holdings(seed, db_session):
    add_holding(db_session, seed, "MF", "50000", name="Parag Parikh Flexi Cap")
    add_holding(db_session, seed, "STOCK", "20000", name="Infosys")
    # sold out - kept with 0 units
    add_holding(db_session, seed, "MF", "0", units="0", name="Old fund")
    add_holding(db_session, seed, "MF", "77777", user_id=2)


# -----------------------------
# Net worth
# -----------------------------
def test_net_worth_adds_bank_accounts_and_investments_minus_liabilities(
    client, seed, db_session, accounts, holdings, fd_payload, liability_payload
):
    fd = create(client, "/fixed-deposits", fd_payload, start_date=(date.today() - timedelta(days=30)).isoformat())
    create(client, "/liabilities", liability_payload)

    data = overview(client)
    net_worth = data["net_worth"]

    assert data["as_of"] == date.today().isoformat()
    assert data["financial_year_start_month"] == 4
    assert components_of(data) == {
        # a negative balance (credit card kept as an account) reduces the assets
        "BANK_ACCOUNTS": Decimal("8500.00"),
        "MUTUAL_FUNDS": Decimal("50000.00"),
        "STOCKS": Decimal("20000.00"),
        "FIXED_DEPOSITS": Decimal(fd["current_value"]),
    }
    counts = {x["component"]: x["count"] for x in net_worth["components"]}
    assert counts == {"BANK_ACCOUNTS": 3, "MUTUAL_FUNDS": 1, "STOCKS": 1, "FIXED_DEPOSITS": 1}

    total_assets = Decimal("78500.00") + Decimal(fd["current_value"])
    assert Decimal(net_worth["total_assets"]) == total_assets
    assert Decimal(net_worth["total_liabilities"]) == Decimal("1000000.00")
    assert Decimal(net_worth["net_worth"]) == total_assets - Decimal("1000000.00")
    assert net_worth["liabilities"] == [
        {"liability_type": "HOME_LOAN", "amount": "1000000.00", "count": 1},
    ]
    assert [x["account_name"] for x in net_worth["bank_accounts"]] == ["Cash", "Credit Card", "HDFC Savings"]
    assert net_worth["prices_as_of"] == date.today().isoformat()


def test_net_worth_share_of_the_assets(client, seed, db_session, holdings):
    data = overview(client)
    shares = {x["component"]: Decimal(x["share_percentage"]) for x in data["net_worth"]["components"]}
    # 10,000 bank + 50,000 MF + 20,000 stocks
    assert shares == {
        "BANK_ACCOUNTS": Decimal("12.50"),
        "MUTUAL_FUNDS": Decimal("62.50"),
        "STOCKS": Decimal("25.00"),
        "FIXED_DEPOSITS": Decimal("0.00"),
    }


def test_net_worth_without_data(client, seed):
    data = overview(client)

    assert Decimal(data["net_worth"]["net_worth"]) == Decimal("10000.00")  # the seeded bank account
    assert Decimal(data["net_worth"]["total_liabilities"]) == Decimal("0")
    assert data["net_worth"]["liabilities"] == []
    assert data["net_worth"]["prices_as_of"] is None
    assert data["attention"] == []
    assert data["upcoming"] == []


def test_closed_liabilities_and_inactive_fds_are_left_out(client, seed, db_session, fd_payload, liability_payload):
    loan = create(client, "/liabilities", liability_payload)
    response = client.put(f"/liabilities/{loan['id']}/status", json={"status": "CLOSED", "closed_date": "2025-06-30"})
    assert response.status_code == 200, response.text
    fd = create(client, "/fixed-deposits", fd_payload)
    response = client.put(f"/fixed-deposits/{fd['id']}/status", json={"status": "CLOSED", "closed_date": "2025-06-30", "closed_amount": "101000"})
    assert response.status_code == 200, response.text

    data = overview(client)
    assert Decimal(data["net_worth"]["total_liabilities"]) == Decimal("0")
    assert components_of(data)["FIXED_DEPOSITS"] == Decimal("0")


def test_other_investment_types_are_grouped(client, seed, db_session):
    # NPS / LIC and types outside the static list
    add_holding(db_session, seed, "NPS", "15000")
    add_holding(db_session, seed, "LIC", "5000", units="1")
    add_holding(db_session, seed, "CRYPTO", "1000")
    components = components_of(overview(client))
    assert components["OTHER_INVESTMENTS"] == Decimal("21000.00")
    assert "GOLD" not in components and "SAVING_SCHEMES" not in components


def test_gold_and_saving_schemes_have_their_own_component(client, seed, db_session):
    add_holding(db_session, seed, "GOLD", "85000", name="24K Coins")
    add_holding(db_session, seed, "GOLD", "40000", name="SGB 2021 V")
    add_holding(db_session, seed, "SSY", "1150000", units="1", name="SSY - Aanya")
    add_holding(db_session, seed, "NSC", "60000", units="1", name="NSC 2023")
    add_holding(db_session, seed, "MF", "50000")

    data = overview(client)
    components = {x["component"]: x for x in data["net_worth"]["components"]}

    # NetWorthComponent.ORDER - gold and saving schemes after the funds / FDs
    assert list(components) == ["BANK_ACCOUNTS", "MUTUAL_FUNDS", "STOCKS", "FIXED_DEPOSITS", "GOLD", "SAVING_SCHEMES"]
    assert (Decimal(components["GOLD"]["amount"]), components["GOLD"]["count"]) == (Decimal("125000.00"), 2)
    assert (Decimal(components["SAVING_SCHEMES"]["amount"]), components["SAVING_SCHEMES"]["count"]) == (Decimal("1210000.00"), 2)
    assert Decimal(data["net_worth"]["total_assets"]) == Decimal("1395000.00")


def test_saving_scheme_without_value_is_not_counted(client, seed, db_session):
    # VALUE holdings always have 1 unit - a fully withdrawn one has no value
    add_holding(db_session, seed, "SSY", "0", units="1")
    assert "SAVING_SCHEMES" not in components_of(overview(client))


# -----------------------------
# Cash flow (this month / FY to date)
# -----------------------------
def test_cash_flow_of_this_month_and_the_financial_year(client, seed, db_session):
    today = date.today()
    add_txn(db_session, today, 50000, seed["salary_id"])
    add_txn(db_session, today, -12000, seed["food_id"])
    add_txn(db_session, today, -999, None)  # uncategorized - left out

    this_month, fy = overview(client)["cash_flow"]

    assert this_month["period"] == "THIS_MONTH"
    assert (this_month["start_date"], this_month["end_date"]) == (today.replace(day=1).isoformat(), today.isoformat())
    assert Decimal(this_month["summary"]["income"]) == Decimal("50000.00")
    assert Decimal(this_month["summary"]["expense"]) == Decimal("12000.00")
    assert Decimal(this_month["summary"]["savings"]) == Decimal("38000.00")
    assert Decimal(this_month["summary"]["savings_rate"]) == Decimal("76.00")
    assert this_month["comparison"]["income"] == "0.00"

    assert fy["period"] == "FY_TO_DATE"
    assert fy["start_date"] == financial_year_start(today, 4).isoformat()
    assert Decimal(fy["summary"]["expense"]) == Decimal("12000.00")
    assert fy["compare_start_date"] == financial_year_start(today, 4).replace(year=financial_year_start(today, 4).year - 1).isoformat()


def test_cash_flow_is_compared_with_the_previous_period(seed, db_session):
    add_txn(db_session, date(2025, 11, 10), -4000, seed["food_id"])
    add_txn(db_session, date(2025, 10, 10), -3000, seed["food_id"])
    add_txn(db_session, date(2025, 10, 20), -9999, seed["food_id"])  # after 15 Oct
    add_txn(db_session, date(2024, 6, 1), -1000, seed["food_id"])

    this_month, fy = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 11, 15))["cash_flow"]

    assert (this_month["compare_start_date"], this_month["compare_end_date"]) == (date(2025, 10, 1), date(2025, 10, 15))
    assert this_month["comparison"]["expense"] == Decimal("3000.00")
    assert (fy["start_date"], fy["end_date"]) == (date(2025, 4, 1), date(2025, 11, 15))
    assert fy["summary"]["expense"] == Decimal("16999.00")
    assert fy["comparison"]["expense"] == Decimal("1000.00")


# -----------------------------
# Attention / upcoming (today injected)
# -----------------------------
def test_emi_due_soon_is_flagged_and_listed_as_upcoming(client, db_session, seed, liability_payload):
    # first EMI on 5 Feb 2025
    loan = create(client, "/liabilities", liability_payload)

    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 2, 1))

    assert types_of(data["attention"]) == ["EMI_DUE_SOON"]
    item = data["attention"][0]
    assert item["severity"] == "WARNING"
    assert (item["reference_id"], item["name"]) == (loan["id"], "SBI Home Loan")
    assert item["event_date"] == date(2025, 2, 5)
    assert item["amount"] == Decimal(loan["monthly_emi"])

    assert data["upcoming"] == [
        {
            "type": "EMI",
            "reference_id": loan["id"],
            "name": "SBI Home Loan",
            "event_date": date(2025, 2, 5),
            "amount": Decimal(loan["monthly_emi"]),
            "is_auto_pay": False,
        }
    ]


def test_emi_due_later_is_upcoming_only(client, db_session, seed, liability_payload):
    create(client, "/liabilities", liability_payload)

    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 1, 20))
    assert data["attention"] == []
    assert types_of(data["upcoming"]) == ["EMI"]

    # more than 30 days ahead
    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 1, 4))
    assert data["upcoming"] == []


def test_overdue_emis_are_flagged_first(client, db_session, seed, liability_payload, fd_payload):
    create(client, "/liabilities", liability_payload)
    # matures on 15 Jan 2026
    create(client, "/fixed-deposits", fd_payload)
    add_holding(db_session, seed, "MF", "1000", last_updated=datetime(2025, 1, 1))

    # 5 Feb and 5 Mar not paid
    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 3, 10))

    assert types_of(data["attention"]) == ["OVERDUE_EMI", "STALE_PRICES"]
    overdue = data["attention"][0]
    assert (overdue["severity"], overdue["count"], overdue["event_date"]) == ("DANGER", 2, date(2025, 2, 5))
    # the overdue EMIs are not "upcoming" - the next one (5 Apr) is
    assert [(x["type"], x["event_date"]) for x in data["upcoming"]] == [("EMI", date(2025, 4, 5))]


def test_upcoming_emi_of_a_loan_paid_ahead(client, db_session, seed, liability_payload):
    loan = create(client, "/liabilities", liability_payload)
    # the EMIs of 5 Feb and 5 Mar paid early
    for payment_date in ("2025-01-30", "2025-01-31"):
        response = client.post(f"/liabilities/{loan['id']}/payments", json={"payment_date": payment_date, "payment_type": "EMI", "amount": loan["monthly_emi"]})
        assert response.status_code == 200, response.text

    # next EMI is the third one (5 Apr) - more than 30 days after 1 Feb
    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 2, 1))
    assert data["upcoming"] == []
    assert data["attention"] == []

    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 3, 10))
    assert [x["event_date"] for x in data["upcoming"]] == [date(2025, 4, 5)]


def test_no_upcoming_emi_once_repaid(client, db_session, seed, liability_payload):
    loan = create(client, "/liabilities", liability_payload)
    response = client.post(
        f"/liabilities/{loan['id']}/payments",
        json={"payment_date": "2025-01-20", "payment_type": "PREPAYMENT", "amount": "1000000"},
    )
    assert response.status_code == 200, response.text

    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 2, 1))
    assert data["upcoming"] == []
    assert data["attention"] == []


def test_fd_maturing_soon_and_overdue(client, db_session, seed, fd_payload):
    fd = create(client, "/fixed-deposits", fd_payload)

    soon = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 12, 20))
    assert types_of(soon["attention"]) == ["FD_MATURING_SOON"]
    assert soon["attention"][0]["severity"] == "INFO"
    assert soon["attention"][0]["event_date"] == date(2026, 1, 15)
    assert soon["attention"][0]["amount"] == Decimal(fd["maturity_amount"])
    assert [(x["type"], x["event_date"]) for x in soon["upcoming"]] == [("FD_MATURITY", date(2026, 1, 15))]

    overdue = FinancialOverviewService.get_overview(db_session, 1, today=date(2026, 1, 20))
    assert types_of(overdue["attention"]) == ["FD_OVERDUE"]
    assert overdue["attention"][0]["severity"] == "WARNING"
    assert overdue["upcoming"] == []


def test_fd_value_is_calculated_as_of_today(client, db_session, seed, fd_payload):
    create(client, "/fixed-deposits", fd_payload)
    today = date(2025, 7, 15)

    data = FinancialOverviewService.get_overview(db_session, 1, today=today)

    item = db_session.query(FixedDeposit).one()
    expected = FixedDepositService.map_fixed_deposit(item, today)["current_value"]
    assert components_of_service(data)["FIXED_DEPOSITS"] == expected


def test_stale_prices(db_session, seed):
    add_holding(db_session, seed, "MF", "1000", last_updated=datetime(2025, 1, 1))
    add_holding(db_session, seed, "STOCK", "2500", last_updated=datetime(2025, 2, 5))
    add_holding(db_session, seed, "MF", "700", last_updated=datetime(2025, 3, 5))

    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 3, 10))

    stale = data["attention"][0]
    assert stale["type"] == "STALE_PRICES"
    # updated more than 30 days ago - the third one is recent
    assert (stale["count"], stale["amount"], stale["event_date"]) == (2, Decimal("3500.00"), date(2025, 1, 1))
    assert data["net_worth"]["prices_as_of"] == date(2025, 1, 1)


def test_saving_scheme_values_are_old_after_a_year(db_session, seed):
    # passbook values are updated once a year - not flagged after 30 days
    add_holding(db_session, seed, "SSY", "150000", units="1", last_updated=datetime(2024, 6, 1))
    add_holding(db_session, seed, "NSC", "50000", units="1", last_updated=datetime(2024, 2, 1))
    add_holding(db_session, seed, "GOLD", "85000", last_updated=datetime(2025, 1, 1))

    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 3, 10))

    stale = data["attention"][0]
    assert stale["type"] == "STALE_PRICES"
    # gold (30 days) and NSC (more than a year) - not the SSY value of June 2024
    assert (stale["count"], stale["amount"], stale["event_date"]) == (2, Decimal("135000.00"), date(2024, 2, 1))
    # only market prices (gold) - the passbook values have none
    assert data["net_worth"]["prices_as_of"] == date(2025, 1, 1)


def test_sold_out_holdings_are_not_flagged(db_session, seed):
    add_holding(db_session, seed, "MF", "0", units="0", last_updated=datetime(2024, 1, 1))
    data = FinancialOverviewService.get_overview(db_session, 1, today=date(2025, 3, 10))
    assert data["attention"] == []
    assert data["net_worth"]["prices_as_of"] is None


def test_attention_order(db_session):
    items = FinancialOverviewService.build_attention(
        liabilities=[
            {"id": "l-1", "name": "B Loan", "is_overdue": False, "is_due_soon": True, "next_due_date": date(2025, 3, 12), "monthly_emi": Decimal("100"), "overdue_emis": 0},
            {"id": "l-2", "name": "A Loan", "is_overdue": False, "is_due_soon": True, "next_due_date": date(2025, 3, 11), "monthly_emi": Decimal("100"), "overdue_emis": 0},
            {"id": "l-3", "name": "C Loan", "is_overdue": True, "is_due_soon": False, "next_due_date": date(2025, 2, 1), "monthly_emi": Decimal("100"), "overdue_emis": 1},
        ],
        fixed_deposits=[
            {"id": "f-1", "name": "FD", "is_overdue": False, "is_maturing_soon": True, "maturity_date": date(2025, 3, 11), "maturity_amount": Decimal("1")},
        ],
        holdings=[],
        today=date(2025, 3, 10),
    )
    # danger, then warnings by date, then info
    assert [x["name"] for x in items] == ["C Loan", "A Loan", "B Loan", "FD"]


def test_other_users_data_is_not_used(client, seed, db_session, accounts):
    add_holding(db_session, seed, "MF", "77777", user_id=2)
    add_txn(db_session, date.today(), -5000, seed["food_id"], user_id=2, account_id=None)

    data = overview(client)
    assert components_of(data)["BANK_ACCOUNTS"] == Decimal("8500.00")
    assert components_of(data)["MUTUAL_FUNDS"] == Decimal("0")
    assert data["cash_flow"][0]["summary"]["expense"] == "0.00"
