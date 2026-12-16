"""
Parsers of the market data files (app/market_data/*_parser.py,
app/market_data/parsing.py) on the sample files of
tests/fixtures/market_data - formats, the rows kept / left out and the
values read.
"""
from datetime import date
from decimal import Decimal

import pytest

from app.market_data.amfi_parser import clean_isin, parse_nav_all
from app.market_data.bhavcopy_parser import BhavcopyFormatError, parse_bhavcopy
from app.market_data.equity_list_parser import parse_equity_list, parse_sector_list
from app.market_data.mfapi_parser import parse_scheme
from app.market_data.parsing import (
    clean_text,
    has_columns,
    header_key,
    pick,
    read_rows,
    to_date,
    to_decimal,
    to_int,
)
from tests.market_data_fakes import fixture_json, fixture_text

D = Decimal
DAY = date(2025, 6, 13)


# -----------------------------
# Helpers
# -----------------------------
@pytest.mark.parametrize(
    "value, expected",
    [(None, None), ("", None), ("  ", None), ("-", None), ("N.A.", None), ("na", None), (" TCS ", "TCS")],
)
def test_clean_text(value, expected):
    assert clean_text(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        ("85.1234", D("85.1234")),
        ("1,234.50", D("1234.50")),
        (" 10 ", D("10")),
        ("N.A.", None),
        ("abc", None),
        ("NaN", None),
        ("Infinity", None),
        (None, None),
    ],
)
def test_to_decimal(value, expected):
    assert to_decimal(value) == expected


def test_to_int():
    assert to_int("1,250,000") == 1250000
    assert to_int("12.0") == 12
    assert to_int("") is None


def test_to_date_tries_each_format():
    formats = ("%d-%b-%Y", "%Y-%m-%d")
    assert to_date("13-Jun-2025", formats) == DAY
    assert to_date("2025-06-13", formats) == DAY
    assert to_date("13/06/2025", formats) is None
    assert to_date(None, formats) is None


@pytest.mark.parametrize(
    "name, key",
    [(" ISIN NUMBER", "isinnumber"), ("ISIN_NUMBER", "isinnumber"), ("IsinNumber", "isinnumber"), ("TckrSymb", "tckrsymb")],
)
def test_header_key(name, key):
    assert header_key(name) == key


def test_read_rows_by_header_names():
    rows = read_rows("\ufeffSYMBOL, SERIES ,ISIN,\r\nTCS , EQ,INE467B01029,\r\n\r\n,,,\r\nINFY,EQ\r\n")
    assert rows == [
        {"symbol": "TCS", "series": "EQ", "isin": "INE467B01029"},
        # short rows get empty values
        {"symbol": "INFY", "series": "EQ", "isin": ""},
    ]
    assert pick(rows[0], "isinnumber", "isin") == "INE467B01029"
    assert pick(rows[0], "nothing") is None
    assert has_columns(rows, "symbol", "isin")
    assert not has_columns(rows, "close")
    assert not has_columns([], "symbol")


# -----------------------------
# AMFI NAVAll.txt
# -----------------------------
@pytest.fixture(scope="module")
def schemes():
    return {scheme.amfi_code: scheme for scheme in parse_nav_all(fixture_text("navall.txt"))}


def test_amfi_reads_every_scheme_row(schemes):
    # header, blank, heading, AMC and broken lines are not schemes
    assert sorted(schemes) == [
        "100001", "100002", "102885", "119062", "119598", "119599",
        "120332", "122639", "122640", "140001",
    ]


def test_amfi_scheme_with_its_headings(schemes):
    fund = schemes["122639"]
    assert fund.name == "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"
    assert (fund.isin_growth, fund.isin_reinvest) == ("INF879O01027", None)
    assert (fund.amc_name, fund.scheme_type, fund.category) == (
        "PPFAS Mutual Fund", "Open Ended Schemes", "Equity Scheme - Flexi Cap Fund",
    )
    assert (fund.plan_type, fund.option_type) == ("DIRECT", "GROWTH")
    assert (fund.nav, fund.nav_date) == (D("85.1234"), DAY)
    assert fund.isins == ["INF879O01027"]


def test_amfi_plan_option_and_isins(schemes):
    assert (schemes["122640"].plan_type, schemes["122640"].option_type) == ("REGULAR", "GROWTH")
    idcw = schemes["119599"]
    assert (idcw.plan_type, idcw.option_type) == ("DIRECT", "IDCW")
    assert idcw.isins == ["INF200K01QY2", "INF200K01QZ9"]
    # "Dividend Yield" is the fund's name, not its option
    assert schemes["120332"].option_type == "GROWTH"
    # ETF: no plan / option in the name
    assert (schemes["102885"].plan_type, schemes["102885"].option_type) == ("REGULAR", None)


def test_amfi_headings_change_with_the_section(schemes):
    assert (schemes["119062"].amc_name, schemes["119062"].category) == ("HDFC Mutual Fund", "Debt Scheme - Liquid Fund")
    closed = schemes["140001"]
    assert (closed.scheme_type, closed.category, closed.amc_name) == ("Close Ended Schemes", "Income", "Axis Mutual Fund")


def test_amfi_missing_values(schemes):
    # N.A. NAV: no price, still listed
    assert schemes["100001"].nav is None
    assert schemes["100001"].nav_date == DAY
    # "-" ISINs
    assert schemes["100002"].isins == []
    assert schemes["100002"].nav_date == date(2020, 1, 2)


def test_amfi_empty_file():
    assert parse_nav_all("") == []
    assert parse_nav_all(None) == []


@pytest.mark.parametrize("value, expected", [("inf879o01027", "INF879O01027"), ("-", None), ("INF87", None), ("", None)])
def test_amfi_isin(value, expected):
    assert clean_isin(value) == expected


def test_amfi_zero_nav_is_no_price():
    text = "Open Ended Schemes(Debt Scheme - Liquid Fund)\nX Mutual Fund\n100;INF000000001;-;X Fund - Direct Plan - Growth;0;13-Jun-2025\n"
    assert parse_nav_all(text)[0].nav is None


# -----------------------------
# MFapi.in
# -----------------------------
def test_mfapi_history_oldest_first():
    scheme = parse_scheme(fixture_json("mfapi_122639.json"), "122639")

    assert scheme.amfi_code == "122639"
    assert scheme.name == "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"
    assert (scheme.fund_house, scheme.category) == ("PPFAS Mutual Fund", "Equity Scheme - Flexi Cap Fund")
    assert (scheme.isin_growth, scheme.isin_reinvest) == ("INF879O01027", None)
    # bad dates / NAVs left out, one NAV a day (the first listed)
    assert [(p.nav_date, p.nav) for p in scheme.navs] == [
        (date(2019, 6, 3), D("25.50000")),
        (date(2025, 6, 9), D("84.10000")),
        (date(2025, 6, 12), D("84.90000")),
        (date(2025, 6, 13), D("85.12340")),
    ]


@pytest.mark.parametrize("data", [None, [], "text", {}, {"meta": {}, "data": []}])
def test_mfapi_without_a_scheme(data):
    assert parse_scheme(data, "1") is None


def test_mfapi_code_from_the_request_when_meta_has_none():
    scheme = parse_scheme({"data": [{"date": "13-06-2025", "nav": "10"}]}, "999")
    assert scheme.amfi_code == "999"
    assert len(scheme.navs) == 1


# -----------------------------
# NSE equity lists / sectors
# -----------------------------
def test_main_board_list():
    stocks = parse_equity_list(fixture_text("nse_equity_list.csv"))
    # no ISIN / a short ISIN: left out
    assert [s.symbol for s in stocks] == ["TCS", "INFY", "RELIANCE"]
    tcs = stocks[0]
    assert (tcs.name, tcs.series, tcs.isin, tcs.listing_date) == (
        "Tata Consultancy Services Limited", "EQ", "INE467B01029", date(2004, 8, 25),
    )


def test_sme_list_with_underscored_headers():
    stocks = parse_equity_list(fixture_text("nse_sme_list.csv"))
    assert [(s.symbol, s.series, s.name) for s in stocks] == [
        ("SMEX", "SM", "SME Example Limited"),
        ("TCS", "SM", "Duplicate Of Main Board"),
    ]


def test_etf_list_without_series():
    [etf] = parse_equity_list(fixture_text("nse_etf_list.csv"))
    assert (etf.symbol, etf.name, etf.series, etf.isin) == (
        "NIFTYBEES", "Nippon India ETF Nifty 50 BeES", "EQ", "INF204KB14I2",
    )
    assert etf.listing_date == date(2002, 1, 8)


def test_name_defaults_to_the_symbol():
    [stock] = parse_equity_list("SYMBOL,ISIN NUMBER\nabc,ine000a01011\n")
    assert (stock.symbol, stock.name, stock.isin) == ("ABC", "ABC", "INE000A01011")


def test_sector_list():
    assert parse_sector_list(fixture_text("nifty500.csv")) == {
        "INE467B01029": "Information Technology",
        "INE009A01021": "Information Technology",
        "INE002A01018": "Oil Gas & Consumable Fuels",
    }


# -----------------------------
# Bhavcopy
# -----------------------------
def by_code(prices):
    return {price.code: price for price in prices}


def test_nse_udiff_bhavcopy():
    prices = by_code(parse_bhavcopy(fixture_text("nse_bhavcopy_udiff.csv"), "NSE", DAY))

    # G-sec (GS) and bond (N1) series, zero close: left out; ETF / SME kept
    assert sorted(prices) == ["INFY", "NEWCO", "NIFTYBEES", "RELIANCE", "SMEX", "TCS"]
    tcs = prices["TCS"]
    assert (tcs.market, tcs.trade_date, tcs.isin, tcs.series, tcs.name) == (
        "NSE", DAY, "INE467B01029", "EQ", "TATA CONSULTANCY SERV LT",
    )
    assert (tcs.open, tcs.high, tcs.low, tcs.close, tcs.previous_close, tcs.volume) == (
        D("3425.00"), D("3460.00"), D("3410.00"), D("3450.55"), D("3420.10"), 1250000,
    )
    assert prices["SMEX"].series == "SM"
    assert prices["NIFTYBEES"].isin == "INF204KB14I2"


def test_bse_udiff_bhavcopy_uses_the_scrip_code():
    prices = by_code(parse_bhavcopy(fixture_text("bse_bhavcopy_udiff.csv"), "BSE", DAY))

    # debt group F left out
    assert sorted(prices) == ["500209", "512345", "532540"]
    tcs = prices["532540"]
    assert (tcs.market, tcs.isin, tcs.series, tcs.close, tcs.previous_close) == (
        "BSE", "INE467B01029", "A", D("3451.00"), D("3421.00"),
    )
    assert prices["512345"].name == "BSE ONLY LTD."


def test_nse_legacy_bhavcopy():
    prices = by_code(parse_bhavcopy(fixture_text("nse_bhavcopy_legacy.csv"), "NSE", date(2024, 7, 1)))

    assert sorted(prices) == ["INFY", "TCS"]
    tcs = prices["TCS"]
    assert (tcs.trade_date, tcs.isin, tcs.name, tcs.close, tcs.previous_close, tcs.volume) == (
        date(2024, 7, 1), "INE467B01029", None, D("3340.00"), D("3310.00"), 900000,
    )


def test_bse_legacy_bhavcopy():
    prices = by_code(parse_bhavcopy(fixture_text("bse_bhavcopy_legacy.csv"), "BSE", date(2024, 7, 1)))

    assert sorted(prices) == ["512345", "532540"]
    tcs = prices["532540"]
    assert (tcs.trade_date, tcs.isin, tcs.series, tcs.name, tcs.close, tcs.volume) == (
        date(2024, 7, 1), "INE467B01029", "A", "TCS LTD", D("3341.00"), 120000,
    )


def test_bhavcopy_date_defaults_to_the_day_asked():
    text = "SYMBOL,SERIES,CLOSE,ISIN,TIMESTAMP\nTCS,EQ,10,INE467B01029,garbage\n"
    [price] = parse_bhavcopy(text, "NSE", DAY)
    assert price.trade_date == DAY


def test_bhavcopy_row_without_isin_is_kept_without_it():
    text = "SYMBOL,SERIES,CLOSE,ISIN\nTCS,EQ,10,\n"
    [price] = parse_bhavcopy(text, "NSE", DAY)
    assert price.isin is None


def test_unknown_bhavcopy_columns():
    with pytest.raises(BhavcopyFormatError, match="Unknown NSE bhavcopy columns"):
        parse_bhavcopy("A,B,C\n1,2,3\n", "NSE", DAY)
    # BSE layout is not read as NSE
    with pytest.raises(BhavcopyFormatError):
        parse_bhavcopy(fixture_text("bse_bhavcopy_legacy.csv"), "NSE", DAY)


def test_empty_bhavcopy():
    assert parse_bhavcopy("", "NSE", DAY) == []


def test_amfi_row_without_a_name_is_left_out():
    text = "Open Ended Schemes(Debt Scheme - Liquid Fund)\nX Mutual Fund\n100;INF000000001;-; ;10;13-Jun-2025\n"
    assert parse_nav_all(text) == []


def test_mfapi_entries_that_are_not_objects_are_left_out():
    scheme = parse_scheme({"meta": {"scheme_code": 1}, "data": ["13-06-2025", None, {"date": "13-06-2025", "nav": "10"}]}, "1")
    assert [(p.nav_date, p.nav) for p in scheme.navs] == [(DAY, D("10"))]
