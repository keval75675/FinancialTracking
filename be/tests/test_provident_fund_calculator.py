"""
Provident fund maths (app/utils/provident_fund_calculator.py) - no
database. Most tests use a 12 % rate: 1 % a month keeps the numbers easy
to check by hand.
"""
from datetime import date
from decimal import Decimal

import pytest

from app.utils.provident_fund_calculator import (
    financial_year_end,
    financial_year_label,
    financial_year_of,
    financial_year_start,
    format_inr,
    is_rate_declared,
    merge_rates,
    negative_balance_warning,
    ppf_deposits_allowed,
    ppf_maturity,
    ppf_maturity_date,
    ppf_tracked_from,
    ppf_warnings,
    project,
    rate_on,
    run_passbook,
)

D = Decimal


def d(value: str) -> date:
    return date.fromisoformat(value)


def entry(on, amount, entry_type="CONTRIBUTION", **values):
    return {"entry_date": d(on), "entry_type": entry_type, "amount": D(str(amount)), **values}


def rate(on, value, **values):
    return {"effective_from": d(on), "interest_rate": D(str(value)), **values}


TWELVE = [rate("2000-04-01", "12")]


def year(result, fy):
    return next(x for x in result["years"] if x["financial_year"] == fy)


# -----------------------------
# Financial year / formatting
# -----------------------------
@pytest.mark.parametrize(
    "on, fy",
    [
        ("2025-03-31", 2024),
        ("2025-04-01", 2025),
        ("2025-12-31", 2025),
        ("2026-01-01", 2025),
    ],
)
def test_financial_year_runs_april_to_march(on, fy):
    assert financial_year_of(d(on)) == fy


def test_financial_year_bounds_and_label():
    assert financial_year_start(2024) == d("2024-04-01")
    assert financial_year_end(2024) == d("2025-03-31")
    assert financial_year_label(2024) == "FY 2024-25"
    assert financial_year_label(2099) == "FY 2099-00"


@pytest.mark.parametrize(
    "value, text",
    [
        ("999", "₹999.00"),
        ("150000", "₹1,50,000.00"),
        ("4068209.22", "₹40,68,209.22"),
        ("12345678.9", "₹1,23,45,678.90"),
        ("-1500", "-₹1,500.00"),
    ],
)
def test_format_inr_uses_indian_grouping(value, text):
    assert format_inr(D(value)) == text


# -----------------------------
# PPF maturity
# -----------------------------
@pytest.mark.parametrize(
    "opened, blocks, maturity",
    [
        # 15 full years after the end of the year of opening
        ("2020-06-10", 0, "2036-04-01"),
        # February is still FY 2020-21
        ("2021-02-15", 0, "2036-04-01"),
        ("2021-04-01", 0, "2037-04-01"),
        # 5 years per extension
        ("2020-06-10", 1, "2041-04-01"),
        ("2020-06-10", 2, "2046-04-01"),
    ],
)
def test_ppf_maturity_date(opened, blocks, maturity):
    assert ppf_maturity_date(d(opened), blocks) == d(maturity)


def test_ppf_maturity_flags():
    soon = ppf_maturity(d("2009-06-10"), 0, d("2025-03-10"))
    assert soon["maturity_date"] == d("2025-04-01")
    assert (soon["days_to_maturity"], soon["is_maturing_soon"], soon["is_matured"]) == (22, True, False)

    matured = ppf_maturity(d("2009-06-10"), 0, d("2025-04-01"))
    assert (matured["is_matured"], matured["is_maturing_soon"]) == (True, False)

    far = ppf_maturity(d("2020-06-10"), 0, d("2025-03-10"))
    assert (far["is_matured"], far["is_maturing_soon"]) == (False, False)


@pytest.mark.parametrize(
    "blocks, with_contribution, on, allowed",
    [
        (0, True, "2036-03-31", True),
        (0, True, "2036-04-01", False),
        # extension with deposits: until the extended maturity
        (1, True, "2038-06-01", True),
        (1, True, "2041-04-01", False),
        # extension without deposits
        (1, False, "2038-06-01", False),
    ],
)
def test_ppf_deposits_allowed(blocks, with_contribution, on, allowed):
    assert ppf_deposits_allowed(d("2020-06-10"), blocks, with_contribution, d(on)) is allowed


# -----------------------------
# Rates
# -----------------------------
def test_own_rate_replaces_the_official_rate_of_the_same_date():
    official = [rate("2023-04-01", "8.25", scheme_type="EPF"), rate("2024-04-01", "8.25", scheme_type="EPF")]
    own = [rate("2024-04-01", "8.3", scheme_type="EPF"), rate("2025-04-01", "8.1", scheme_type="EPF")]
    merged = merge_rates(official, own)

    assert [(x["effective_from"].year, x["interest_rate"], x["source"]) for x in merged] == [
        (2023, D("8.25"), "OFFICIAL"),
        (2024, D("8.3"), "USER"),
        (2025, D("8.1"), "USER"),
    ]
    assert merged[1]["official_rate"] == D("8.25")
    assert merged[2]["official_rate"] is None


def test_rate_on():
    rates = [rate("2020-04-01", "7.1"), rate("2016-04-01", "8.1"), rate("2016-10-01", "8.0")]
    assert rate_on(rates, d("2016-09-30")) == (D("8.1"), False)
    assert rate_on(rates, d("2016-10-01")) == (D("8.0"), False)
    assert rate_on(rates, d("2025-01-01")) == (D("7.1"), False)
    # before the first rate: the first rate, provisional
    assert rate_on(rates, d("2010-01-01")) == (D("8.1"), True)
    assert rate_on([], d("2025-01-01")) == (D("0"), True)


def test_epf_rate_is_declared_per_financial_year():
    rates = [rate("2024-04-01", "8.25")]
    assert is_rate_declared("EPF", rates, 2024) is True
    assert is_rate_declared("EPF", rates, 2025) is False
    # PPF: the rate in force applies
    assert is_rate_declared("PPF", rates, 2025) is True
    assert is_rate_declared("PPF", rates, 2023) is False


# -----------------------------
# Monthly interest rules
# -----------------------------
@pytest.mark.parametrize(
    "deposit_on, interest",
    [
        # up to the 5th: earns for April too - 12 months of 1 %
        ("2024-04-05", "1200.00"),
        # after the 5th: from May - 11 months
        ("2024-04-06", "1100.00"),
        ("2024-04-30", "1100.00"),
        # March deposit after the 5th earns nothing this year
        ("2025-03-06", "0.00"),
    ],
)
def test_ppf_deposits_up_to_the_5th_earn_for_the_month(deposit_on, interest):
    result = run_passbook("PPF", [entry(deposit_on, 10000)], TWELVE, d("2025-03-31"))
    assert year(result, 2024)["interest"] == D(interest)
    assert year(result, 2024)["interest_source"] == "CALCULATED"


@pytest.mark.parametrize("deposit_on", ["2024-04-01", "2024-04-05", "2024-04-30"])
def test_epf_contributions_earn_from_the_next_month(deposit_on):
    result = run_passbook("EPF", [entry(deposit_on, 10000)], TWELVE, d("2025-03-31"))
    # May - March: 11 months
    assert year(result, 2024)["interest"] == D("1100.00")


@pytest.mark.parametrize("scheme", ["EPF", "PPF"])
def test_opening_balance_earns_from_its_own_month(scheme):
    result = run_passbook(scheme, [entry("2024-04-20", 10000, "OPENING_BALANCE")], TWELVE, d("2025-03-31"))
    assert year(result, 2024)["interest"] == D("1200.00")
    assert year(result, 2024)["opening_balance_entry"] == D("10000.00")


@pytest.mark.parametrize("scheme", ["EPF", "PPF"])
def test_withdrawal_stops_earning_from_its_month(scheme):
    entries = [
        entry("2024-04-01", 100000, "OPENING_BALANCE"),
        entry("2024-10-20", 50000, "WITHDRAWAL"),
    ]
    result = run_passbook(scheme, entries, TWELVE, d("2025-03-31"))
    fy = year(result, 2024)
    # Apr - Sep on 1,00,000 + Oct - Mar on 50,000
    assert fy["interest"] == D("9000.00")
    assert fy["withdrawals"] == D("50000.00")
    assert fy["closing_balance"] == D("59000.00")
    october = fy["months"][6]
    assert (october["label"], october["eligible_balance"]) == ("Oct 2024", D("50000.00"))


def test_ppf_lowest_balance_after_the_5th_counts():
    entries = [
        entry("2024-04-01", 100000, "OPENING_BALANCE"),
        # out on the 10th, back in on the 20th - the month earns on 40,000
        entry("2024-05-10", 60000, "WITHDRAWAL"),
        entry("2024-05-20", 60000),
    ]
    result = run_passbook("PPF", entries, TWELVE, d("2025-03-31"))
    may = year(result, 2024)["months"][1]
    assert may["eligible_balance"] == D("40000.00")
    assert may["closing_balance"] == D("100000.00")


def test_rate_changes_apply_from_their_month():
    rates = [rate("2024-04-01", "12"), rate("2024-07-01", "6")]
    result = run_passbook("PPF", [entry("2024-04-01", 100000, "OPENING_BALANCE")], rates, d("2025-03-31"))
    fy = year(result, 2024)
    # 3 months at 1 % + 9 months at 0.5 %
    assert fy["interest"] == D("7500.00")
    assert fy["interest_rate"] == D("12")
    assert [m["interest_rate"] for m in fy["months"][2:4]] == [D("12"), D("6")]


# -----------------------------
# Yearly credit / compounding
# -----------------------------
def test_calculated_interest_is_credited_on_31_march_and_compounds():
    result = run_passbook("PPF", [entry("2023-04-01", 100000, "OPENING_BALANCE")], TWELVE, d("2025-03-31"))
    first, second = year(result, 2023), year(result, 2024)

    assert (first["interest"], first["closing_balance"]) == (D("12000.00"), D("112000.00"))
    # next year earns on the credited interest too
    assert second["opening_balance"] == D("112000.00")
    assert (second["interest"], second["closing_balance"]) == (D("13440.00"), D("125440.00"))
    assert result["balance"] == D("125440.00")
    assert result["total_interest"] == D("25440.00")
    assert result["accrued_interest"] == D("0")


def test_interest_entry_replaces_the_calculated_interest():
    entries = [
        entry("2023-04-01", 100000, "OPENING_BALANCE"),
        entry("2024-03-31", 11000, "INTEREST", interest_fy=2023, id="interest-2023"),
    ]
    result = run_passbook("EPF", entries, TWELVE, d("2025-03-31"))
    first = year(result, 2023)

    assert (first["interest"], first["interest_source"]) == (D("11000.00"), "ACTUAL")
    assert first["interest_entry_id"] == "interest-2023"
    # the calculated figure is still reported, to compare
    assert first["calculated_interest"] == D("12000.00")
    assert first["closing_balance"] == D("111000.00")
    assert result["balances"]["interest-2023"] == D("111000.00")
    # next year on the actual balance
    assert year(result, 2024)["interest"] == D("13320.00")


def test_late_interest_credit_counts_from_31_march():
    # EPF interest of FY 2023-24 credited in August 2024
    entries = [
        entry("2023-04-01", 100000, "OPENING_BALANCE"),
        entry("2024-08-20", 11000, "INTEREST", interest_fy=2023),
    ]
    result = run_passbook("EPF", entries, TWELVE, d("2025-03-31"))
    assert year(result, 2023)["closing_balance"] == D("111000.00")
    # April - July of FY 2024-25 already earn on it
    assert year(result, 2024)["months"][0]["eligible_balance"] == D("111000.00")


def test_interest_paid_with_a_settlement_during_the_year():
    entries = [
        entry("2024-04-01", 100000, "OPENING_BALANCE"),
        entry("2024-10-10", 6000, "INTEREST", interest_fy=2024),
        entry("2024-10-10", 106000, "WITHDRAWAL"),
    ]
    result = run_passbook("EPF", entries, TWELVE, d("2025-03-31"))
    fy = year(result, 2024)
    assert (fy["interest"], fy["interest_source"]) == (D("6000.00"), "ACTUAL")
    assert result["balance"] == D("0.00")
    assert result["negative_balance"] is None


def test_current_year_interest_is_accrued_not_credited():
    entries = [entry("2024-04-01", 100000, "OPENING_BALANCE")]
    result = run_passbook("PPF", entries, TWELVE, d("2024-11-15"))
    fy = year(result, 2024)

    # April - October complete
    assert (fy["interest"], fy["interest_source"], fy["is_current"]) == (D("7000.00"), "ACCRUED", True)
    # the whole year if nothing else is paid in / out
    assert fy["projected_interest"] == D("12000.00")
    assert fy["closing_balance"] == D("100000.00")
    assert result["balance"] == D("100000.00")
    assert result["accrued_interest"] == D("7000.00")
    assert result["current_value"] == D("107000.00")
    assert result["interest_earned"] == D("7000.00")
    assert len(fy["months"]) == 8
    assert [m["is_complete"] for m in fy["months"][-2:]] == [True, False]


def test_entries_after_as_of_are_left_out():
    entries = [entry("2024-04-01", 1000, "OPENING_BALANCE"), entry("2024-12-01", 5000)]
    result = run_passbook("PPF", entries, TWELVE, d("2024-11-30"))
    assert result["total_contributions"] == D("0.00")
    assert result["balance"] == D("1000.00")


def test_totals_and_epf_shares():
    entries = [
        entry("2024-04-01", 50000, "OPENING_BALANCE", employee_share=D("30000"), employer_share=D("20000")),
        entry("2024-05-15", 4300, employee_share=D("1800"), employer_share=D("550"), vpf_share=D("1950"),
              pension_share=D("1250"), id="may"),
        entry("2024-06-15", 4300),
        entry("2024-07-01", 20000, "TRANSFER_IN"),
        entry("2024-08-01", 5000, "TRANSFER_OUT"),
        entry("2024-09-01", 10000, "WITHDRAWAL"),
    ]
    result = run_passbook("EPF", entries, TWELVE, d("2025-03-31"))

    assert result["opening_balance"] == D("50000.00")
    assert result["total_contributions"] == D("8600.00")
    assert result["total_transfers_in"] == D("20000.00")
    assert result["total_transfers_out"] == D("5000.00")
    assert result["total_withdrawals"] == D("10000.00")
    # split of the contributions (the opening balance keeps its own)
    assert (result["employee_share"], result["employer_share"], result["vpf_share"]) == (
        D("1800.00"), D("550.00"), D("1950.00"),
    )
    # EPS is information only - never in the balance
    assert result["pension_share"] == D("1250.00")
    assert result["balances"]["may"] == D("54300.00")
    assert result["balance"] == D("63600.00") + year(result, 2024)["interest"]


def test_negative_balance_is_reported():
    entries = [entry("2024-04-01", 1000, "OPENING_BALANCE"), entry("2024-06-10", 1500, "WITHDRAWAL")]
    result = run_passbook("PPF", entries, TWELVE, d("2025-03-31"))
    assert result["negative_balance"] == {"entry_date": d("2024-06-10"), "amount": D("500.00")}

    [warning] = negative_balance_warning(result["negative_balance"])
    assert (warning["code"], warning["financial_year"], warning["amount"]) == ("NEGATIVE_BALANCE", 2024, D("500.00"))
    # interest is never paid on a negative balance
    assert all(m["eligible_balance"] >= 0 for m in year(result, 2024)["months"])


def test_epf_rate_of_the_year_not_declared_is_provisional():
    rates = [rate("2023-04-01", "8.25"), rate("2024-04-01", "8.25")]
    result = run_passbook("EPF", [entry("2024-04-01", 1000, "OPENING_BALANCE")], rates, d("2025-06-30"))
    assert year(result, 2024)["rate_is_provisional"] is False
    assert year(result, 2025)["rate_is_provisional"] is True
    assert result["rate_is_provisional"] is True
    # the last declared rate is used meanwhile
    assert result["current_interest_rate"] == D("8.25")


def test_years_start_at_the_first_entry():
    result = run_passbook("PPF", [entry("2023-06-01", 1000)], TWELVE, d("2025-03-31"))
    assert [x["financial_year"] for x in result["years"]] == [2023, 2024]
    assert result["years"][0]["label"] == "FY 2023-24"


def test_no_entries():
    result = run_passbook("PPF", [], TWELVE, d("2025-03-31"))
    assert result["years"] == []
    assert result["balance"] == result["current_value"] == D("0")


def test_same_day_money_in_before_money_out():
    entries = [
        entry("2024-06-10", 500, "WITHDRAWAL", id="out"),
        entry("2024-06-10", 500, "CONTRIBUTION", id="in"),
    ]
    result = run_passbook("PPF", entries, TWELVE, d("2024-06-30"))
    assert result["negative_balance"] is None
    assert (result["balances"]["in"], result["balances"]["out"]) == (D("500"), D("0"))


# -----------------------------
# PPF warnings
# -----------------------------
def test_ppf_limit_is_a_warning_per_year():
    entries = [entry("2024-04-05", 100000), entry("2024-12-01", 60000), entry("2025-04-05", 150000)]
    warnings = ppf_warnings(d("2020-06-10"), 0, True, entries, d("2025-06-01"))
    limit = [x for x in warnings if x["code"] == "PPF_LIMIT_EXCEEDED"]
    assert [(x["financial_year"], x["amount"]) for x in limit] == [(2024, D("10000.00"))]
    assert "₹1,60,000.00" in limit[0]["message"] and "₹10,000.00" in limit[0]["message"]


def test_ppf_minimum_of_completed_years():
    entries = [entry("2023-04-05", 1000), entry("2024-05-01", 400)]
    warnings = ppf_warnings(d("2023-04-01"), 0, True, entries, d("2025-06-01"))
    minimum = [x for x in warnings if x["code"] == "PPF_MINIMUM_NOT_MET"]
    # FY 2024-25 short by 100; the current year FY 2025-26 is not judged yet
    assert [(x["financial_year"], x["amount"]) for x in minimum] == [(2024, D("100.00"))]


def test_ppf_minimum_is_checked_from_the_opening_balance():
    # tracked from an opening balance in Nov 2023: FY 2023-24 is only partly
    # recorded, FY 2024-25 onwards is checked
    entries = [entry("2023-11-01", 500000, "OPENING_BALANCE")]
    warnings = ppf_warnings(d("2015-06-10"), 0, True, entries, d("2025-06-01"))
    assert [x["financial_year"] for x in warnings] == [2024]
    assert ppf_tracked_from(d("2015-06-10"), entries) == 2024
    assert ppf_tracked_from(d("2015-06-10"), [entry("2023-04-01", 1, "OPENING_BALANCE")]) == 2023
    assert ppf_tracked_from(d("2015-06-10"), []) == 2015


def test_ppf_after_maturity():
    entries = [entry(f"{y}-04-05", 1000) for y in range(2009, 2025)] + [entry("2025-05-01", 1000)]

    # matured 1 Apr 2025, not extended: deposit flagged, no minimum expected after maturity
    warnings = ppf_warnings(d("2009-06-10"), 0, True, entries, d("2026-06-01"))
    assert [(x["code"], x["entry_date"]) for x in warnings] == [("PPF_DEPOSIT_AFTER_MATURITY", d("2025-05-01"))]

    # extended with contribution: fine
    assert ppf_warnings(d("2009-06-10"), 1, True, entries, d("2026-01-01")) == []

    # extended without contribution: still flagged
    warnings = ppf_warnings(d("2009-06-10"), 1, False, entries, d("2026-06-01"))
    assert [x["code"] for x in warnings] == ["PPF_DEPOSIT_AFTER_MATURITY"]


# -----------------------------
# Projection (calculator)
# -----------------------------
def test_ppf_projection_matches_the_well_known_maturity_value():
    # 1.5 lakh by 5 April every year, 15 years at 7.1 %: Rs 40,68,209
    result = project("PPF", 2020, 15, D("7.1"), D("150000"), "YEARLY")
    assert D("4068209") <= result["maturity_amount"] < D("4068210")
    assert result["total_contributions"] == D("2250000.00")
    assert result["total_interest"] == result["maturity_amount"] - D("2250000")
    assert len(result["years"]) == 15
    assert (result["start_date"], result["end_date"]) == (d("2020-04-01"), d("2035-03-31"))
    # first year: 1,50,000 x 7.1 %
    assert result["years"][0]["interest"] == D("10650.00")


def test_epf_projection_monthly_contributions():
    # 10,000 a month at 8.25 %: each earns from the next month -> 68.75 x (0 + 1 + ... + 11)
    result = project("EPF", 2024, 1, D("8.25"), D("10000"), "MONTHLY")
    assert result["total_interest"] == D("4537.50")
    assert result["maturity_amount"] == D("124537.50")


def test_projection_with_opening_balance_and_yearly_increase():
    result = project("EPF", 2024, 2, D("12"), D("1000"), "MONTHLY", D("100000"), D("10"))
    assert result["opening_balance"] == D("100000.00")
    # 12 x 1,000 then 12 x 1,100
    assert result["total_contributions"] == D("25200.00")
    assert [x["contributions"] for x in result["years"]] == [D("12000.00"), D("13200.00")]
    assert result["years"][1]["opening_balance"] == result["years"][0]["closing_balance"]
