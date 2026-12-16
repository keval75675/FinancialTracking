"""
Provident funds in the financial overview: net worth, investments tab,
attention (PPF maturity / yearly minimum / yearly limit) and upcoming
PPF maturities.
"""
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.models.investment_account import InvestmentAccount
from app.models.provident_fund import ProvidentFundInterestRate
from app.services.financial_overview_service import FinancialOverviewService
from app.services.investment_overview_service import InvestmentOverviewService
from app.utils.investment_overview_calculator import (
    build_asset_allocation,
    summarize,
    summarize_provident_funds,
)

API = "/provident-funds"
D = Decimal


# -----------------------------
# Helpers / fixtures
# -----------------------------
@pytest.fixture()
def rates(db_session, seed):
    for scheme, on, value in (("EPF", "2023-04-01", "8.25"), ("EPF", "2024-04-01", "8.25"), ("PPF", "2020-04-01", "7.1")):
        db_session.add(ProvidentFundInterestRate(
            id=uuid.uuid4(), scheme_type=scheme, effective_from=date.fromisoformat(on), interest_rate=D(value),
        ))
    db_session.commit()


@pytest.fixture()
def account_ids(db_session, seed):
    epf = InvestmentAccount(id=uuid.uuid4(), name="EPFO", account_type="EPF", user_id=1)
    ppf = InvestmentAccount(id=uuid.uuid4(), name="SBI PPF", account_type="PPF", user_id=1)
    db_session.add_all([epf, ppf])
    db_session.commit()
    return {"EPF": str(epf.id), "PPF": str(ppf.id)}


def create_fund(client, account_ids, scheme_type, name, opening_date, **values):
    response = client.post(API, json={
        "investment_account_id": account_ids[scheme_type],
        "scheme_type": scheme_type,
        "name": name,
        "opening_date": opening_date,
        **values,
    })
    assert response.status_code == 200, response.text
    return response.json()


def add_entry(client, fund, entry_date, amount, entry_type="CONTRIBUTION"):
    response = client.post(f"{API}/{fund['id']}/entries", json={
        "entry_date": entry_date, "amount": amount, "entry_type": entry_type,
    })
    assert response.status_code == 200, response.text


def get_fund(client, fund):
    return client.get(f"{API}/{fund['id']}").json()


@pytest.fixture()
def funds(client, rates, account_ids):
    """An EPF, a PPF, an inactive EPF (still counts) and a closed PPF (does not)."""
    epf = create_fund(client, account_ids, "EPF", "EPF - Infosys", "2018-07-02")
    add_entry(client, epf, "2023-04-01", "200000", "OPENING_BALANCE")
    add_entry(client, epf, "2023-05-15", "4000")

    ppf = create_fund(client, account_ids, "PPF", "SBI PPF", "2023-04-01")
    add_entry(client, ppf, "2023-04-05", "100000")

    old_epf = create_fund(client, account_ids, "EPF", "EPF - TCS", "2015-01-05")
    add_entry(client, old_epf, "2023-04-01", "50000", "OPENING_BALANCE")
    client.put(f"{API}/{old_epf['id']}/status", json={"status": "INACTIVE"})

    closed = create_fund(client, account_ids, "PPF", "Old PPF", "2023-04-01", account_number="PPF-OLD")
    add_entry(client, closed, "2023-04-05", "70000")
    client.put(f"{API}/{closed['id']}/status", json={"status": "CLOSED", "closed_date": "2024-04-01"})

    return {
        "epf": get_fund(client, epf),
        "ppf": get_fund(client, ppf),
        "old_epf": get_fund(client, old_epf),
        "closed": get_fund(client, closed),
    }


def components_of(data):
    return {x["component"]: x for x in data["net_worth"]["components"]}


# -----------------------------
# Net worth
# -----------------------------
def test_net_worth_includes_open_provident_funds(client, funds):
    data = client.get("/financial-overview").json()
    components = components_of(data)

    open_funds = [funds["epf"], funds["ppf"], funds["old_epf"]]
    expected = sum(D(x["current_value"]) for x in open_funds)
    assert D(components["PROVIDENT_FUNDS"]["amount"]) == expected
    assert components["PROVIDENT_FUNDS"]["count"] == 3
    # order: after the fixed deposits
    assert list(components) == ["BANK_ACCOUNTS", "MUTUAL_FUNDS", "STOCKS", "FIXED_DEPOSITS", "PROVIDENT_FUNDS"]
    # the seeded bank account (10,000) + the provident funds
    assert D(data["net_worth"]["total_assets"]) == D("10000") + expected
    assert D(data["net_worth"]["net_worth"]) == D("10000") + expected


def test_no_provident_fund_component_without_funds(client, seed):
    components = components_of(client.get("/financial-overview").json())
    assert "PROVIDENT_FUNDS" not in components


def test_pension_share_is_not_in_the_net_worth(client, rates, account_ids):
    epf = create_fund(client, account_ids, "EPF", "EPF", "2023-04-01")
    response = client.post(f"{API}/{epf['id']}/entries", json={
        "entry_date": "2023-04-15", "employee_share": "1800", "employer_share": "550", "pension_share": "1250",
    })
    assert response.status_code == 200, response.text
    fund = get_fund(client, epf)
    # 2,350 + interest only
    assert D(fund["balance"]) - D(fund["total_interest"]) == D("2350")
    components = components_of(client.get("/financial-overview").json())
    assert D(components["PROVIDENT_FUNDS"]["amount"]) == D(fund["current_value"])


# -----------------------------
# Investments tab
# -----------------------------
def test_investments_tab_includes_provident_funds(client, funds):
    data = client.get("/financial-overview/investments").json()
    open_funds = [funds["epf"], funds["ppf"], funds["old_epf"]]
    value = sum(D(x["current_value"]) for x in open_funds)
    interest = sum(D(x["interest_earned"]) for x in open_funds)

    summary = data["summary"]
    assert D(summary["total_value"]) == value
    assert summary["provident_funds_count"] == 3
    # invested = value - interest earned, gain = interest
    assert D(summary["total_invested"]) == value - interest
    assert D(summary["total_gain"]) == interest

    [allocation] = data["allocation"]
    assert (allocation["asset"], D(allocation["amount"]), allocation["count"]) == ("PROVIDENT_FUNDS", value, 3)
    assert D(allocation["gain"]) == interest
    assert D(allocation["share_percentage"]) == D("100.00")

    accounts = {x["account_name"]: x for x in data["accounts"]}
    assert set(accounts) == {"EPFO", "SBI PPF"}
    assert accounts["EPFO"]["count"] == 2
    assert accounts["EPFO"]["account_type"] == "EPF"

    section = data["provident_funds"]
    assert (section["count"], section["epf_count"], section["ppf_count"]) == (3, 2, 1)
    assert D(section["total_value"]) == value
    assert D(section["epf_value"]) == D(funds["epf"]["current_value"]) + D(funds["old_epf"]["current_value"])
    assert D(section["ppf_value"]) == D(funds["ppf"]["current_value"])
    # biggest first, closed left out
    assert [x["name"] for x in section["funds"]] == ["EPF - Infosys", "SBI PPF", "EPF - TCS"]
    ppf_line = section["funds"][1]
    assert (ppf_line["scheme_type"], ppf_line["maturity_date"]) == ("PPF", "2039-04-01")

    assert data["concentration"]["positions_count"] == 3


def test_investments_total_matches_the_net_worth(client, funds, fd_payload):
    client.post("/fixed-deposits", json=fd_payload)
    overview = client.get("/financial-overview").json()
    investments = sum(
        D(x["amount"]) for x in overview["net_worth"]["components"] if x["component"] != "BANK_ACCOUNTS"
    )
    data = client.get("/financial-overview/investments").json()
    assert D(data["summary"]["total_value"]) == investments


def test_empty_provident_fund_section(client, seed):
    data = client.get("/financial-overview/investments").json()
    assert data["provident_funds"]["count"] == 0
    assert data["provident_funds"]["funds"] == []
    assert data["summary"]["provident_funds_count"] == 0


def test_calculator_keeps_working_without_provident_funds():
    assert summarize([], [])["provident_funds_count"] == 0
    line = {
        "current_value": D("110"), "invested_amount": D("100"), "name": "PPF", "scheme_type": "PPF",
        "balance": D("110"), "accrued_interest": D("0"), "interest_earned": D("10"), "current_year_contributions": D("0"),
    }
    summary = summarize([], [], [line])
    assert (summary["total_value"], summary["total_invested"], summary["total_gain"]) == (D("110.00"), D("100.00"), D("10.00"))
    [allocation] = build_asset_allocation([], [], [line])
    assert allocation["asset"] == "PROVIDENT_FUNDS"
    assert summarize_provident_funds([line])["ppf_value"] == D("110.00")


# -----------------------------
# Attention / upcoming (as of a given day)
# -----------------------------
def attention_of(db_session, today):
    return FinancialOverviewService.get_overview(db_session, 1, today=today)


def by_type(items, kind):
    return [x for x in items if x["type"] == kind]


def test_ppf_maturing_soon_then_matured(client, db_session, rates, account_ids):
    # opened in FY 2009-10 -> matures 1 Apr 2025
    ppf = create_fund(client, account_ids, "PPF", "Old SBI PPF", "2009-06-10")
    add_entry(client, ppf, "2024-04-05", "1000")

    data = attention_of(db_session, date(2025, 3, 10))
    [soon] = by_type(data["attention"], "PPF_MATURING_SOON")
    assert (soon["severity"], soon["reference_id"], soon["event_date"]) == ("INFO", ppf["id"], date(2025, 4, 1))
    [upcoming] = by_type(data["upcoming"], "PPF_MATURITY")
    assert (upcoming["name"], upcoming["event_date"]) == ("Old SBI PPF", date(2025, 4, 1))

    data = attention_of(db_session, date(2025, 5, 1))
    [matured] = by_type(data["attention"], "PPF_MATURED")
    assert matured["severity"] == "WARNING"
    assert D(matured["amount"]) > D("1000")
    assert by_type(data["upcoming"], "PPF_MATURITY") == []

    # extended: no longer flagged
    client.put(f"{API}/{ppf['id']}", json={
        "investment_account_id": account_ids["PPF"], "scheme_type": "PPF", "name": "Old SBI PPF",
        "opening_date": "2009-06-10", "extension_blocks": 1,
    })
    data = attention_of(db_session, date(2025, 5, 1))
    assert by_type(data["attention"], "PPF_MATURED") == []


def test_ppf_minimum_due_in_the_last_quarter(client, db_session, rates, account_ids):
    ppf = create_fund(client, account_ids, "PPF", "SBI PPF", "2020-06-10")
    add_entry(client, ppf, "2023-04-05", "1000")

    # FY 2024-25: nothing deposited yet
    [due] = by_type(attention_of(db_session, date(2025, 2, 10))["attention"], "PPF_MINIMUM_DUE")
    assert (due["severity"], due["event_date"], D(due["amount"])) == ("WARNING", date(2025, 3, 31), D("500.00"))

    # not before the last quarter
    assert by_type(attention_of(db_session, date(2024, 10, 10))["attention"], "PPF_MINIMUM_DUE") == []

    # part paid: the rest is due
    add_entry(client, ppf, "2024-05-01", "300")
    [due] = by_type(attention_of(db_session, date(2025, 2, 10))["attention"], "PPF_MINIMUM_DUE")
    assert D(due["amount"]) == D("200.00")

    add_entry(client, ppf, "2024-06-01", "200")
    assert by_type(attention_of(db_session, date(2025, 2, 10))["attention"], "PPF_MINIMUM_DUE") == []


def test_inactive_ppf_is_not_asked_for_the_minimum(client, db_session, rates, account_ids):
    ppf = create_fund(client, account_ids, "PPF", "SBI PPF", "2020-06-10")
    add_entry(client, ppf, "2023-04-05", "1000")
    client.put(f"{API}/{ppf['id']}/status", json={"status": "INACTIVE"})
    assert by_type(attention_of(db_session, date(2025, 2, 10))["attention"], "PPF_MINIMUM_DUE") == []


def test_ppf_limit_is_per_person(client, db_session, rates, account_ids):
    first = create_fund(client, account_ids, "PPF", "SBI PPF", "2020-06-10")
    second = create_fund(client, account_ids, "PPF", "Post Office PPF", "2021-06-10")
    add_entry(client, first, "2024-05-01", "100000")
    add_entry(client, second, "2024-05-01", "100000")
    # EPF contributions do not count
    epf = create_fund(client, account_ids, "EPF", "EPF", "2020-06-10")
    add_entry(client, epf, "2024-05-01", "500000")

    [item] = by_type(attention_of(db_session, date(2025, 2, 10))["attention"], "PPF_LIMIT_EXCEEDED")
    assert (item["reference_id"], item["name"], item["count"]) == (None, None, 2)
    assert (D(item["amount"]), item["event_date"]) == (D("50000.00"), date(2025, 3, 31))

    # next year starts fresh
    assert by_type(attention_of(db_session, date(2025, 4, 10))["attention"], "PPF_LIMIT_EXCEEDED") == []


def test_closed_and_epf_accounts_raise_no_ppf_attention(client, db_session, rates, account_ids):
    ppf = create_fund(client, account_ids, "PPF", "Old SBI PPF", "2009-06-10")
    add_entry(client, ppf, "2024-04-05", "1000")
    client.put(f"{API}/{ppf['id']}/status", json={"status": "CLOSED", "closed_date": "2024-05-01"})
    create_fund(client, account_ids, "EPF", "EPF", "2009-06-10")

    data = attention_of(db_session, date(2025, 3, 10))
    assert [x for x in data["attention"] if x["type"].startswith("PPF")] == []
    assert data["upcoming"] == []


def test_provident_funds_as_of_the_given_day(client, db_session, rates, account_ids):
    ppf = create_fund(client, account_ids, "PPF", "SBI PPF", "2023-04-01")
    add_entry(client, ppf, "2023-04-05", "100000")
    add_entry(client, ppf, "2024-04-04", "50000")

    data = InvestmentOverviewService.get_investments(db_session, 1, today=date(2024, 11, 15))
    [line] = data["provident_funds"]["funds"]
    # 1,07,100 credited + 50,000, 7 months accrued
    assert (line["balance"], line["accrued_interest"], line["current_value"]) == (
        D("157100.00"), D("6506.56"), D("163606.56"),
    )
    assert data["summary"]["total_value"] == D("163606.56")
