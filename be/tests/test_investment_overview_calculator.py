from datetime import date, datetime
from decimal import Decimal

from app.utils.investment_overview_calculator import (
    add_shares,
    build_account_allocation,
    build_asset_allocation,
    build_concentration,
    build_group_allocation,
    build_maturity_ladder,
    build_top_movers,
    fd_line,
    holding_line,
    summarize,
    summarize_deposits,
)

STALE_BEFORE = datetime(2025, 10, 16)


def holding(name, investment_type, value, invested, account="acc-1", category=None, sector=None, last_updated=datetime(2025, 11, 10), **overrides):
    """A holding as mapped by InvestmentHoldingService."""
    return {
        "id": f"h-{name}",
        "investment_name": name,
        "investment_code": name[:4].upper(),
        "investment_type": investment_type,
        "investment_account_id": account,
        "account_name": {"acc-1": "Zerodha", "acc-2": "MF Folios", "acc-fd": "SBI FDs"}[account],
        "category": category,
        "sector": sector,
        "units": Decimal("10"),
        "average_price": Decimal(invested) / 10,
        "current_price": Decimal(value) / 10,
        "current_value": Decimal(value),
        "invested_amount": Decimal(invested),
        "last_updated": last_updated,
        **overrides,
    }


def deposit(name, principal, value, maturity_date, interest_payout="CUMULATIVE", total_interest="10000", progress="50", **overrides):
    """An active FD as mapped by FixedDepositService."""
    return {
        "id": f"fd-{name}",
        "name": name,
        "bank_name": "SBI",
        "investment_account_id": "acc-fd",
        "account_name": "SBI FDs",
        "principal_amount": Decimal(principal),
        "interest_rate": Decimal("7"),
        "interest_payout": interest_payout,
        "start_date": date(2025, 1, 1),
        "maturity_date": maturity_date,
        "maturity_amount": Decimal(principal) + (Decimal(total_interest) if interest_payout == "CUMULATIVE" else 0),
        "current_value": Decimal(value),
        "total_interest": Decimal(total_interest),
        "days_remaining": 100,
        "progress_percentage": Decimal(progress),
        "is_overdue": False,
        "is_maturing_soon": False,
        **overrides,
    }


def lines():
    holdings = [
        holding("Flexi Cap", "MF", "60000", "50000", category="Flexi Cap"),
        holding("Index Fund", "MF", "30000", "32000", account="acc-2", category="Index Fund"),
        holding("Liquid Fund", "MF", "10000", "10000", account="acc-2"),
        # imported from a CAS statement - no purchase cost
        holding("Infosys", "STOCK", "40000", "0", sector="IT", last_updated=datetime(2025, 9, 1)),
        holding("HDFC Bank", "STOCK", "20000", "16000", sector="Banking"),
    ]
    deposits = [
        deposit("FD A", "100000", "104000", date(2025, 12, 10)),
        deposit("FD B", "50000", "50000", date(2026, 3, 5), interest_payout="QUARTERLY", total_interest="3500", progress="40"),
    ]
    return (
        [holding_line(x, STALE_BEFORE) for x in holdings],
        [fd_line(x) for x in deposits],
    )


# -----------------------------
# Lines
# -----------------------------
def test_holding_with_cost():
    line = holding_line(holding("Flexi Cap", "MF", "60000", "50000"), STALE_BEFORE)

    assert line["asset"] == "MUTUAL_FUNDS"
    assert line["has_cost"] is True
    assert line["invested_amount"] == Decimal("50000.00")
    assert line["gain"] == Decimal("10000.00")
    assert line["gain_percentage"] == Decimal("20.00")
    assert line["average_price"] == Decimal("5000")
    assert line["is_stale"] is False


def test_holding_without_cost_has_no_gain():
    line = holding_line(holding("Infosys", "STOCK", "40000", "0"), STALE_BEFORE)

    assert line["asset"] == "STOCKS"
    assert line["has_cost"] is False
    assert line["current_value"] == Decimal("40000.00")
    # never the whole value as "profit"
    assert line["invested_amount"] is None
    assert line["gain"] is None
    assert line["gain_percentage"] is None
    assert line["average_price"] is None


def test_holding_of_another_type_and_stale_prices():
    # a type outside the static list - shown under other investments
    line = holding_line(holding("Bitcoin", "CRYPTO", "5000", "4000", last_updated=datetime(2025, 10, 15)), STALE_BEFORE)
    assert line["asset"] == "OTHER_INVESTMENTS"
    assert (line["type_label"], line["valuation_mode"]) == ("CRYPTO", "MARKET")
    assert line["is_stale"] is True
    assert holding_line(holding("X", "MF", "1", "1", last_updated=None), STALE_BEFORE)["is_stale"] is True


def test_gold_and_saving_scheme_holdings_have_their_own_asset():
    gold = holding_line(holding("24K Coins", "GOLD", "85000", "60000"), STALE_BEFORE)
    assert (gold["asset"], gold["type_label"], gold["valuation_mode"]) == ("GOLD", "Gold", "MARKET")
    assert gold["gain"] == Decimal("25000.00")

    # VALUE type: units = 1, prices = invested / value
    ssy = holding_line(
        holding("SSY - Aanya", "SSY", "1150000", "900000", units=Decimal("1"), average_price=Decimal("900000"), current_price=Decimal("1150000")),
        STALE_BEFORE,
    )
    assert (ssy["asset"], ssy["type_label"], ssy["valuation_mode"]) == ("SAVING_SCHEMES", "Sukanya Samriddhi Yojana", "VALUE")
    assert (ssy["invested_amount"], ssy["gain"], ssy["gain_percentage"]) == (Decimal("900000.00"), Decimal("250000.00"), Decimal("27.78"))

    nps = holding_line(holding("NPS Tier 1", "NPS", "1000", "900"), STALE_BEFORE)
    assert nps["asset"] == "OTHER_INVESTMENTS"


def test_asset_allocation_order_with_gold_and_saving_schemes():
    holdings = [
        holding_line(holding("Other", "LIC", "300", "200"), STALE_BEFORE),
        holding_line(holding("SSY", "SSY", "200", "150"), STALE_BEFORE),
        holding_line(holding("Gold", "GOLD", "100", "80"), STALE_BEFORE),
        holding_line(holding("Fund", "MF", "400", "300"), STALE_BEFORE),
    ]
    allocation = build_asset_allocation(holdings, [])
    assert [x["asset"] for x in allocation] == ["MUTUAL_FUNDS", "GOLD", "SAVING_SCHEMES", "OTHER_INVESTMENTS"]
    assert [x["share_percentage"] for x in allocation] == [Decimal("40.00"), Decimal("10.00"), Decimal("20.00"), Decimal("30.00")]


def test_group_allocation_by_investment_type():
    holdings = [
        holding_line(holding("Coins", "GOLD", "300", "200"), STALE_BEFORE),
        holding_line(holding("SGB", "GOLD", "100", "80"), STALE_BEFORE),
        holding_line(holding("SSY", "SSY", "600", "500"), STALE_BEFORE),
    ]
    groups = build_group_allocation(holdings, "type_label")
    assert [(x["name"], x["amount"], x["count"], x["share_percentage"]) for x in groups] == [
        ("Sukanya Samriddhi Yojana", Decimal("600.00"), 1, Decimal("60.00")),
        ("Gold", Decimal("400.00"), 2, Decimal("40.00")),
    ]


def test_cumulative_fd_interest_is_the_accrued_value():
    line = fd_line(deposit("FD A", "100000", "104000", date(2025, 12, 10), total_interest="10000"))

    assert line["interest_earned"] == Decimal("4000.00")
    assert line["interest_to_earn"] == Decimal("6000.00")
    assert line["maturity_amount"] == Decimal("110000.00")


def test_payout_fd_interest_is_paid_out_pro_rata():
    # the value stays at the principal
    line = fd_line(deposit("FD B", "50000", "50000", date(2026, 3, 5), interest_payout="QUARTERLY", total_interest="3500", progress="40"))

    assert line["interest_earned"] == Decimal("1400.00")
    assert line["interest_to_earn"] == Decimal("2100.00")
    assert line["maturity_amount"] == Decimal("50000.00")


def test_fd_past_maturity_has_no_interest_left():
    line = fd_line(deposit("FD C", "100000", "110000", date(2025, 10, 1), total_interest="10000", progress="100", is_overdue=True))
    assert (line["interest_earned"], line["interest_to_earn"]) == (Decimal("10000.00"), Decimal("0.00"))


# -----------------------------
# Summary / allocation
# -----------------------------
def test_summary_gain_covers_positions_with_a_known_cost():
    holdings, deposits = lines()
    summary = summarize(holdings, deposits)

    assert summary["total_value"] == Decimal("314000.00")
    # 50,000 + 32,000 + 10,000 + 16,000 + FDs 1,50,000 (Infosys has no cost)
    assert summary["total_invested"] == Decimal("258000.00")
    # 10,000 - 2,000 + 0 + 4,000 + FD 4,000
    assert summary["total_gain"] == Decimal("16000.00")
    assert summary["gain_percentage"] == Decimal("6.20")
    assert (summary["holdings_count"], summary["fixed_deposits_count"]) == (5, 2)
    assert (summary["without_cost_count"], summary["without_cost_value"]) == (1, Decimal("40000.00"))


def test_summary_of_an_empty_portfolio():
    summary = summarize([], [])
    assert summary["total_value"] == summary["total_invested"] == summary["total_gain"] == Decimal("0")
    assert summary["gain_percentage"] is None


def test_asset_allocation():
    holdings, deposits = lines()
    allocation = {x["asset"]: x for x in build_asset_allocation(holdings, deposits)}

    assert list(allocation) == ["MUTUAL_FUNDS", "STOCKS", "FIXED_DEPOSITS"]
    funds = allocation["MUTUAL_FUNDS"]
    assert (funds["amount"], funds["invested_amount"], funds["gain"], funds["count"]) == (
        Decimal("100000.00"),
        Decimal("92000.00"),
        Decimal("8000.00"),
        3,
    )
    assert funds["share_percentage"] == Decimal("31.85")

    # the gain of stocks covers HDFC Bank only; Infosys' value is counted apart
    stocks = allocation["STOCKS"]
    assert (stocks["amount"], stocks["invested_amount"], stocks["gain"], stocks["without_cost_value"]) == (
        Decimal("60000.00"),
        Decimal("16000.00"),
        Decimal("4000.00"),
        Decimal("40000.00"),
    )
    assert allocation["FIXED_DEPOSITS"]["gain"] == Decimal("4000.00")


def test_asset_allocation_without_any_cost():
    holdings = [holding_line(holding("Infosys", "STOCK", "40000", "0"), STALE_BEFORE)]
    stocks = build_asset_allocation(holdings, [])[0]
    assert (stocks["invested_amount"], stocks["gain"], stocks["gain_percentage"]) == (None, None, None)
    assert stocks["share_percentage"] == Decimal("100.00")


def test_account_allocation():
    holdings, deposits = lines()
    accounts = build_account_allocation(holdings, deposits, {"acc-1": "STOCK", "acc-fd": "FD"})

    assert [(x["account_name"], x["account_type"], x["amount"], x["count"]) for x in accounts] == [
        ("SBI FDs", "FD", Decimal("154000.00"), 2),
        ("Zerodha", "STOCK", Decimal("120000.00"), 3),
        ("MF Folios", None, Decimal("40000.00"), 2),
    ]
    assert accounts[0]["share_percentage"] == Decimal("49.04")


def test_group_allocation_keeps_not_specified_last():
    holdings, _ = lines()
    funds = [x for x in holdings if x["asset"] == "MUTUAL_FUNDS"]
    groups = build_group_allocation(funds, "category")

    assert [(x["name"], x["amount"], x["share_percentage"]) for x in groups] == [
        ("Flexi Cap", Decimal("60000.00"), Decimal("60.00")),
        ("Index Fund", Decimal("30000.00"), Decimal("30.00")),
        (None, Decimal("10000.00"), Decimal("10.00")),
    ]


def test_group_allocation_treats_blank_names_as_not_specified():
    holdings = [
        holding_line(holding("A", "STOCK", "100", "0", sector="  "), STALE_BEFORE),
        holding_line(holding("B", "STOCK", "300", "0", sector=None), STALE_BEFORE),
    ]
    groups = build_group_allocation(holdings, "sector")
    assert [(x["name"], x["amount"], x["count"]) for x in groups] == [(None, Decimal("400.00"), 2)]


# -----------------------------
# Holdings
# -----------------------------
def test_holdings_biggest_first_with_their_share():
    holdings, _ = lines()
    result = add_shares(holdings, Decimal("314000"))

    assert [x["name"] for x in result] == ["Flexi Cap", "Infosys", "Index Fund", "HDFC Bank", "Liquid Fund"]
    assert result[0]["share_percentage"] == Decimal("19.11")


def test_top_movers_use_known_costs_only():
    holdings, _ = lines()
    movers = build_top_movers(holdings, 5)

    # Flexi Cap +20%, HDFC Bank +25%; Liquid Fund 0% is neither
    assert [x["name"] for x in movers["gainers"]] == ["HDFC Bank", "Flexi Cap"]
    assert [x["name"] for x in movers["losers"]] == ["Index Fund"]
    assert build_top_movers(holdings, 1)["gainers"][0]["name"] == "HDFC Bank"


def test_concentration_of_the_biggest_positions():
    holdings, deposits = lines()
    result = build_concentration(holdings, deposits, 3)

    assert result["positions_count"] == 7
    assert result["top_count"] == 3
    assert [(x["name"], x["asset"]) for x in result["top_positions"]] == [
        ("FD A", "FIXED_DEPOSITS"),
        ("Flexi Cap", "MUTUAL_FUNDS"),
        ("FD B", "FIXED_DEPOSITS"),
    ]
    # 1,04,000 + 60,000 + 50,000 of 3,14,000
    assert result["top_share_percentage"] == Decimal("68.15")


def test_concentration_of_an_empty_portfolio():
    result = build_concentration([], [], 5)
    assert (result["positions_count"], result["top_count"], result["top_share_percentage"]) == (0, 0, Decimal("0"))


# -----------------------------
# Fixed deposits
# -----------------------------
def test_maturity_ladder_by_month():
    _, deposits = lines()
    ladder = build_maturity_ladder(deposits, date(2025, 11, 15), 6)

    assert [x["label"] for x in ladder["months"]] == ["Nov 2025", "Dec 2025", "Jan 2026", "Feb 2026", "Mar 2026", "Apr 2026"]
    amounts = {x["key"]: (x["amount"], x["principal_amount"], x["count"]) for x in ladder["months"] if x["count"]}
    assert amounts == {
        "2025-12": (Decimal("110000.00"), Decimal("100000.00"), 1),
        # payout FD - the principal comes back
        "2026-03": (Decimal("50000.00"), Decimal("50000.00"), 1),
    }
    assert ladder["months"][0]["start_date"] == date(2025, 11, 1)
    assert ladder["months"][0]["end_date"] == date(2025, 11, 30)
    assert ladder["later"]["count"] == ladder["overdue"]["count"] == 0


def test_maturity_ladder_overdue_and_later():
    deposits = [
        fd_line(deposit("Old", "10000", "11000", date(2025, 11, 10), total_interest="1000", is_overdue=True)),
        fd_line(deposit("Today", "20000", "21000", date(2025, 11, 15), total_interest="1000")),
        fd_line(deposit("Long", "30000", "31000", date(2027, 1, 1), total_interest="5000")),
    ]
    ladder = build_maturity_ladder(deposits, date(2025, 11, 15), 12)

    assert (ladder["overdue"]["amount"], ladder["overdue"]["count"]) == (Decimal("11000.00"), 1)
    # maturing today is this month, not overdue
    assert (ladder["months"][0]["amount"], ladder["months"][0]["count"]) == (Decimal("21000.00"), 1)
    assert (ladder["later"]["amount"], ladder["later"]["principal_amount"], ladder["later"]["count"]) == (
        Decimal("35000.00"),
        Decimal("30000.00"),
        1,
    )
    assert ladder["months"][-1]["label"] == "Oct 2026"


def test_deposit_summary():
    _, deposits = lines()
    summary = summarize_deposits(deposits)

    assert summary["active_count"] == 2
    assert summary["total_principal"] == Decimal("150000.00")
    assert summary["total_current_value"] == Decimal("154000.00")
    assert summary["total_maturity_amount"] == Decimal("160000.00")
    assert summary["interest_earned"] == Decimal("5400.00")
    assert summary["interest_to_earn"] == Decimal("8100.00")
    assert summary["average_interest_rate"] == Decimal("7.00")


def test_deposit_summary_without_deposits():
    summary = summarize_deposits([])
    assert summary["active_count"] == 0
    assert summary["average_interest_rate"] == Decimal("0")
