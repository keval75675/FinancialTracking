"""
Pure helpers of the market data: trust of the price sources, fund plan /
option from AMFI names, IST dates / due times of the jobs, chart points,
holding value from the master price, and the investment type flags.
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest

from app.constants.investment_type import INVESTMENT_TYPES, MARKET_DATA_STALE_DAYS, InvestmentType
from app.constants.market_data import PriceRank, PriceSource
from app.utils.holding_valuation import market_valuation, percentage, valued_at
from app.utils.investment_type import is_priced_by_market_data, stale_after_days
from app.utils.market_calendar import (
    IST,
    catch_up_days,
    is_due,
    is_weekday,
    last_due_at,
    now_ist,
    parse_time_of_day,
    previous_weekday,
    to_ist,
    today_ist,
    weekdays_between,
)
from app.utils.mf_scheme import is_direct_growth, option_type_of, parse_heading, plan_type_of
from app.utils.price_series import downsample
from app.utils.price_source import UNKNOWN_RANK, can_replace, rank_of

D = Decimal


# -----------------------------
# Price sources
# -----------------------------
def test_every_source_has_a_rank():
    assert set(PriceRank.RANK) == set(PriceSource.ALL)


@pytest.mark.parametrize(
    "stored, new, replaced",
    [
        (None, "MIGRATION", True),
        ("MIGRATION", "CAS", True),
        ("CAS", "AMFI", True),
        ("AMFI", "AMFI", True),
        ("MFAPI", "AMFI", True),
        ("AMFI", "MFAPI", False),
        ("AMFI", "CAS", False),
        ("NSE", "YFINANCE", False),
        ("MANUAL", "CAS", True),
        ("CAS", "MANUAL", False),
        ("UNKNOWN", "MIGRATION", True),
    ],
)
def test_more_trusted_source_replaces(stored, new, replaced):
    assert can_replace(stored, new) is replaced


def test_unknown_source_is_least_trusted():
    assert rank_of("SOMETHING") == UNKNOWN_RANK > rank_of(PriceSource.MIGRATION)


# -----------------------------
# Fund names
# -----------------------------
@pytest.mark.parametrize(
    "name, plan, option, direct_growth",
    [
        ("Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "DIRECT", "GROWTH", True),
        ("HDFC Mid-Cap Opportunities Fund - Growth Option - Direct Plan", "DIRECT", "GROWTH", True),
        ("SBI BLUE CHIP FUND - DIRECT PLAN - GROWTH", "DIRECT", "GROWTH", True),
        ("Axis Long Term Equity Fund - Direct Growth", "DIRECT", "GROWTH", True),
        ("Nippon India Growth Fund - Direct Plan Growth Plan - Growth Option", "DIRECT", "GROWTH", True),
        ("ICICI Prudential Dividend Yield Equity Fund - Direct Plan - Growth", "DIRECT", "GROWTH", True),
        ("Kotak Bond Fund - Direct Plan - Cumulative", "DIRECT", "GROWTH", True),
        ("SBI Blue Chip Fund-Regular Plan-Growth", "REGULAR", "GROWTH", False),
        ("SBI Blue Chip Fund - Direct Plan - IDCW", "DIRECT", "IDCW", False),
        ("Axis Liquid Fund - Direct Plan - Daily IDCW Reinvestment", "DIRECT", "IDCW", False),
        ("HDFC Top 100 Fund - Dividend Option - Direct Plan", "DIRECT", "IDCW", False),
        ("UTI Nifty Fund - Direct Plan - Income Distribution cum Capital Withdrawal", "DIRECT", "IDCW", False),
        ("Franklin India Bluechip Fund - Growth", "REGULAR", "GROWTH", False),
        ("Nippon India ETF Nifty 50 BeES", "REGULAR", None, False),
        ("Fund - Direct Plan - Bonus", "DIRECT", "IDCW", False),
        ("", "REGULAR", None, False),
        (None, "REGULAR", None, False),
    ],
)
def test_plan_and_option_from_the_name(name, plan, option, direct_growth):
    assert plan_type_of(name) == plan
    assert option_type_of(name) == option
    assert is_direct_growth(name) is direct_growth


@pytest.mark.parametrize(
    "line, heading",
    [
        ("Open Ended Schemes(Equity Scheme - Large Cap Fund)", ("Open Ended Schemes", "Equity Scheme - Large Cap Fund")),
        ("Close Ended Schemes ( Income )", ("Close Ended Schemes", "Income")),
        ("Interval Fund Schemes(Income)", ("Interval Fund Schemes", "Income")),
        ("SBI Mutual Fund", None),
        ("122639;INF879O01027;-;X;1;13-Jun-2025", None),
    ],
)
def test_section_heading(line, heading):
    assert parse_heading(line) == heading


# -----------------------------
# Calendar
# -----------------------------
def test_ist_now():
    assert now_ist().utcoffset() == timedelta(hours=5, minutes=30)
    assert today_ist() in {(datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()}


def test_to_ist_takes_naive_times_as_utc():
    assert to_ist(datetime(2025, 6, 13, 18, 30)) == datetime(2025, 6, 14, 0, 0, tzinfo=IST)
    assert to_ist(datetime(2025, 6, 13, 18, 30, tzinfo=timezone.utc)).hour == 0


def test_weekdays():
    friday, saturday, monday = date(2025, 6, 13), date(2025, 6, 14), date(2025, 6, 16)
    assert is_weekday(friday) and not is_weekday(saturday)
    assert weekdays_between(friday, monday) == [friday, monday]
    assert weekdays_between(monday, friday) == []
    assert previous_weekday(monday) == friday
    assert previous_weekday(date(2025, 6, 15)) == friday


@pytest.mark.parametrize(
    "value, expected",
    [("19:00", time(19, 0)), (" 07:30 ", time(7, 30)), ("25:00", time(8, 0)), ("abc", time(8, 0)), (None, time(8, 0))],
)
def test_time_of_day(value, expected):
    assert parse_time_of_day(value, "08:00") == expected


def test_time_of_day_needs_a_good_default():
    with pytest.raises(ValueError):
        parse_time_of_day(None, "later")


def test_last_due_time():
    at = time(19, 0)
    evening = datetime(2025, 6, 13, 20, 0, tzinfo=IST)
    morning = datetime(2025, 6, 13, 9, 0, tzinfo=IST)
    assert last_due_at(evening, at) == datetime(2025, 6, 13, 19, 0, tzinfo=IST)
    assert last_due_at(morning, at) == datetime(2025, 6, 12, 19, 0, tzinfo=IST)


def test_job_is_due_until_it_succeeds_after_its_time():
    at = time(19, 0)
    now = datetime(2025, 6, 13, 20, 0, tzinfo=IST)
    assert is_due(now, at, None)
    # succeeded yesterday evening - due again since 19:00 today
    assert is_due(now, at, datetime(2025, 6, 12, 19, 30, tzinfo=IST))
    # succeeded after 19:00 today
    assert not is_due(now, at, datetime(2025, 6, 13, 19, 5, tzinfo=IST))
    # morning: yesterday's evening run is enough
    morning = datetime(2025, 6, 14, 8, 0, tzinfo=IST)
    assert not is_due(morning, at, datetime(2025, 6, 13, 19, 5, tzinfo=IST))
    # machine was off last evening: due in the morning (catch up)
    assert is_due(morning, at, datetime(2025, 6, 12, 19, 5, tzinfo=IST))
    # stored in UTC without zone
    assert not is_due(now, at, datetime(2025, 6, 13, 13, 35))


def test_catch_up_days():
    friday, monday = date(2025, 6, 13), date(2025, 6, 16)
    assert catch_up_days(friday, monday, 10) == [monday]
    assert catch_up_days(monday, monday, 10) == []
    assert catch_up_days(date(2025, 6, 2), monday, 3) == [date(2025, 6, 12), friday, monday]
    assert catch_up_days(date(2025, 6, 2), monday, 0) == []
    # nothing loaded yet: today, or the last weekday on a weekend
    assert catch_up_days(None, monday, 10) == [monday]
    assert catch_up_days(None, date(2025, 6, 15), 10) == [friday]


# -----------------------------
# Chart points
# -----------------------------
def prices(*days):
    return [{"price_date": day, "close": D(index)} for index, day in enumerate(days)]


def test_every_day():
    points = prices(date(2025, 6, 2), date(2025, 6, 3))
    assert downsample(points, "DAY") == points


def test_last_price_of_each_week():
    points = prices(date(2025, 6, 2), date(2025, 6, 6), date(2025, 6, 9), date(2025, 12, 29), date(2026, 1, 2))
    assert [p["price_date"] for p in downsample(points, "WEEK")] == [
        date(2025, 6, 6), date(2025, 6, 9),
        # ISO week 1 of 2026 starts on 29 Dec 2025
        date(2026, 1, 2),
    ]


def test_last_price_of_each_month():
    points = prices(date(2025, 5, 30), date(2025, 6, 2), date(2025, 6, 30), date(2026, 6, 1))
    assert [p["price_date"] for p in downsample(points, "MONTH")] == [date(2025, 5, 30), date(2025, 6, 30), date(2026, 6, 1)]


# -----------------------------
# Holding value
# -----------------------------
def test_value_from_the_master_price():
    value = market_valuation(D("100.5"), D("50"), D("5025"), D("60"), D("59.5"))
    assert value == {
        "current_price": D("60"),
        "invested_amount": D("5025.00"),
        "current_value": D("6030.00"),
        "profit_loss": D("1005.00"),
        "profit_percentage": D("20.00"),
        "day_change": D("50.25"),
        "day_change_percentage": D("0.84"),
        "has_price": True,
    }


def test_invested_from_units_when_not_stored():
    assert market_valuation(D("10"), D("150"), None, D("100"), None)["invested_amount"] == D("1500.00")


@pytest.mark.parametrize("price", [None, D("0")])
def test_no_price_is_worth_nothing(price):
    value = market_valuation(D("10"), D("150"), D("1500"), price, D("100"))
    assert (value["current_price"], value["current_value"], value["profit_loss"]) == (D("0"), D("0.00"), D("-1500.00"))
    assert value["profit_percentage"] == D("-100.00")
    assert (value["day_change"], value["has_price"]) == (None, False)


def test_no_day_change_without_previous_close():
    for previous in (None, D("0")):
        value = market_valuation(D("10"), D("1"), D("10"), D("2"), previous)
        assert value["day_change"] is None and value["day_change_percentage"] is None


def test_percentage_of_nothing_invested():
    assert percentage(D("10"), D("0")) == D("0")
    assert market_valuation(D("0"), D("0"), D("0"), D("10"), None)["profit_percentage"] == D("0")


def test_valued_at():
    assert valued_at(date(2025, 6, 13)) == datetime(2025, 6, 13)
    assert valued_at(None) is None


# -----------------------------
# Investment types
# -----------------------------
def test_only_funds_and_stocks_are_priced_by_the_market_data():
    assert [code for code in InvestmentType.ALL if is_priced_by_market_data(code)] == ["MF", "STOCK"]
    assert InvestmentType.MARKET_DATA == ["MF", "STOCK"]
    assert all("priced_by_market_data" in settings for settings in INVESTMENT_TYPES.values())
    # types outside the list are priced on the holding
    assert is_priced_by_market_data("CRYPTO") is False


def test_market_data_prices_are_old_after_a_week():
    assert stale_after_days("MF") == stale_after_days("STOCK") == MARKET_DATA_STALE_DAYS == 7


def test_period_key_of_a_day_is_the_day():
    from app.utils.price_series import period_key

    assert period_key(date(2025, 6, 13), "DAY") == date(2025, 6, 13)
    assert period_key(date(2025, 6, 13), "WEEK") == (2025, 24)
    assert period_key(date(2025, 6, 13), "MONTH") == (2025, 6)
