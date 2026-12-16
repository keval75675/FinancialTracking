"""
Daily market data jobs on the sample files (no network):
  MF_DAILY      AMFI list -> funds + NAVs (app/services/mutual_fund_sync_service.py)
  STOCK_MASTER  NSE lists -> stocks + sectors (app/services/stock_sync_service.py)
  STOCK_DAILY   NSE / BSE bhavcopy -> prices, catch up of missed days
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.market_data.http_client import MarketDataDownloadError
from app.models.investment_master import InvestmentMaster
from app.models.market_data import InvestmentPriceHistory
from app.services.market_data_run_service import JobResult
from app.services.mutual_fund_sync_service import MutualFundSyncService
from app.services.stock_sync_service import StockSyncService
from tests.market_data_fakes import (
    EQUITY_LIST_URL,
    ETF_LIST_URL,
    SECTOR_LIST_URL,
    SME_LIST_URL,
    FakeFeeds,
    failure,
    fixture_text,
    sector_lists,
    stock_lists,
)

D = Decimal
FRIDAY = date(2025, 6, 13)


def add_master(db_session, investment_type, code, user_id=None, **values):
    master = InvestmentMaster(
        id=uuid.uuid4(), investment_type=investment_type, code=code,
        name=values.pop("name", code), user_id=user_id, is_active=True, **values,
    )
    db_session.add(master)
    db_session.commit()
    return master


def by_code(db_session, investment_type=None):
    query = db_session.query(InvestmentMaster)
    if investment_type:
        query = query.filter_by(investment_type=investment_type)
    return {master.code: master for master in query}


def prices_of(db_session, master, market):
    return {
        p.price_date: p
        for p in db_session.query(InvestmentPriceHistory).filter_by(investment_id=master.id, market=market)
    }


# -----------------------------
# MF_DAILY
# -----------------------------
@pytest.fixture()
def nav_feeds():
    return FakeFeeds(nav_all=fixture_text("navall.txt"))


def test_mf_daily_adds_direct_growth_funds_with_their_nav(db_session, seed, nav_feeds):
    result = JobResult()
    MutualFundSyncService.run_daily(db_session, nav_feeds, result, today=FRIDAY)

    funds = by_code(db_session, "MF")
    # regular / IDCW schemes and the ETF are not added
    assert sorted(funds) == ["100001", "100002", "119062", "119598", "120332", "122639", "140001"]
    assert (result.rows_read, result.masters_created, result.masters_updated) == (10, 7, 0)
    # 100001 has no NAV (N.A.)
    assert result.prices_upserted == 6
    assert result.data_date == FRIDAY

    fund = funds["122639"]
    assert (fund.last_price, fund.last_price_date, fund.price_source) == (D("85.1234"), FRIDAY, "AMFI")
    assert fund.last_synced_at is not None
    assert prices_of(db_session, fund, "NAV")[FRIDAY].source == "AMFI"
    assert funds["100001"].last_price is None
    # a NAV of 2020 (wound up) is still its latest price
    assert (funds["100002"].last_price, funds["100002"].last_price_date) == (D("10.5"), date(2020, 1, 2))


def test_mf_daily_prices_existing_funds_of_any_plan(db_session, seed, nav_feeds):
    regular = add_master(db_session, "MF", "122640", data_source="CAS", name="PPFAS Regular")
    idcw = add_master(db_session, "MF", "OLD-IDCW", isin="INF200K01QZ9", user_id=1, name="SBI IDCW")

    MutualFundSyncService.run_daily(db_session, nav_feeds, JobResult(), today=FRIDAY)

    assert (regular.last_price, regular.data_source, regular.plan_type) == (D("78.5"), "AMFI", "REGULAR")
    assert (idcw.code, idcw.user_id, idcw.last_price, idcw.option_type) == ("119599", None, D("60.2"), "IDCW")


def test_mf_daily_leaves_out_etfs_traded_on_an_exchange(db_session, seed, nav_feeds):
    etf = add_master(db_session, "STOCK", "NIFTYBEES", isin="INF204KB14I2", data_source="NSE")
    MutualFundSyncService.run_daily(db_session, nav_feeds, JobResult(), today=FRIDAY)
    assert "102885" not in by_code(db_session, "MF")
    assert etf.last_price is None


def test_mf_daily_again_changes_nothing(db_session, seed, nav_feeds):
    MutualFundSyncService.run_daily(db_session, nav_feeds, JobResult(), today=FRIDAY)
    result = JobResult()
    MutualFundSyncService.run_daily(db_session, nav_feeds, result, today=FRIDAY)
    assert (result.masters_created, result.masters_updated) == (0, 0)
    assert db_session.query(InvestmentPriceHistory).count() == 6


def test_mf_daily_keeps_a_more_trusted_nav(db_session, seed, nav_feeds):
    """A statement NAV (CAS) of the day is replaced, the AMFI one is kept."""
    fund = add_master(db_session, "MF", "122639", data_source="CAS", amfi_code="122639")
    db_session.add(InvestmentPriceHistory(investment_id=fund.id, market="NAV", price_date=FRIDAY, close=D("80"), source="CAS"))
    db_session.commit()

    MutualFundSyncService.run_daily(db_session, nav_feeds, JobResult(), today=FRIDAY)

    price = prices_of(db_session, fund, "NAV")[FRIDAY]
    assert (price.close, price.source) == (D("85.1234"), "AMFI")


def test_mf_daily_sets_missing_funds_inactive(db_session, seed, nav_feeds, monkeypatch):
    monkeypatch.setattr("app.services.master_sync_service.MIN_SCHEMES_FOR_DEACTIVATION", 5)
    gone = add_master(db_session, "MF", "999999", data_source="AMFI", amfi_code="999999", missing_since=FRIDAY - timedelta(days=10))

    result = JobResult()
    MutualFundSyncService.run_daily(db_session, nav_feeds, result, today=FRIDAY)

    assert gone.is_active is False
    assert result.masters_deactivated == 1


def test_mf_daily_never_deactivates_from_a_short_list(db_session, seed, nav_feeds):
    result = JobResult()
    MutualFundSyncService.run_daily(db_session, nav_feeds, result, today=FRIDAY)
    assert [w["type"] for w in result.warnings] == ["DEACTIVATION_SKIPPED"]


def test_mf_daily_without_the_list_fails(db_session, seed):
    with pytest.raises(MarketDataDownloadError, match="file not found"):
        MutualFundSyncService.run_daily(db_session, FakeFeeds(nav_all=None), JobResult(), today=FRIDAY)


def test_mf_daily_with_an_empty_list_fails(db_session, seed):
    with pytest.raises(ValueError, match="no scheme"):
        MutualFundSyncService.run_daily(db_session, FakeFeeds(nav_all="Scheme Code;..."), JobResult(), today=FRIDAY)


def test_mf_daily_download_error_is_raised(db_session, seed):
    with pytest.raises(MarketDataDownloadError):
        MutualFundSyncService.run_daily(db_session, FakeFeeds(nav_all=failure()), JobResult(), today=FRIDAY)


# -----------------------------
# STOCK_MASTER
# -----------------------------
def test_stock_master_adds_the_listed_stocks(db_session, seed):
    feeds = FakeFeeds(lists=stock_lists(), sectors=sector_lists())
    result = JobResult()
    StockSyncService.run_master(db_session, feeds, result, today=FRIDAY)

    stocks = by_code(db_session, "STOCK")
    # main board, SME (its TCS row is the main board one), ETF
    assert sorted(stocks) == ["INFY", "NIFTYBEES", "RELIANCE", "SMEX", "TCS"]
    assert (result.rows_read, result.masters_created, result.failed) == (5, 5, 0)
    assert result.data_date == FRIDAY

    tcs = stocks["TCS"]
    assert (tcs.name, tcs.nse_series, tcs.isin, tcs.exchange, tcs.sector) == (
        "Tata Consultancy Services Limited", "EQ", "INE467B01029", "NSE", "Information Technology",
    )
    assert (stocks["SMEX"].nse_series, stocks["SMEX"].sector) == ("SM", None)
    assert (stocks["NIFTYBEES"].category, stocks["NIFTYBEES"].isin) == ("ETF", "INF204KB14I2")


def test_stock_master_again_updates_nothing(db_session, seed):
    feeds = FakeFeeds(lists=stock_lists(), sectors=sector_lists())
    StockSyncService.run_master(db_session, feeds, JobResult(), today=FRIDAY)
    result = JobResult()
    StockSyncService.run_master(db_session, feeds, result, today=FRIDAY)
    assert (result.masters_created, result.masters_updated) == (0, 0)


def test_stock_master_with_a_failed_list_is_partial(db_session, seed):
    feeds = FakeFeeds(lists=stock_lists(**{SME_LIST_URL: failure(SME_LIST_URL)}), sectors=sector_lists())
    result = JobResult()
    StockSyncService.run_master(db_session, feeds, result, today=FRIDAY)

    assert result.failed == 1
    assert result.warnings[0]["type"] == "DOWNLOAD_FAILED"
    assert "SMEX" not in by_code(db_session, "STOCK")


def test_stock_master_missing_and_unreadable_lists(db_session, seed):
    feeds = FakeFeeds(lists=stock_lists(**{SME_LIST_URL: None, ETF_LIST_URL: "no,stocks\n1,2\n"}), sectors={})
    result = JobResult()
    StockSyncService.run_master(db_session, feeds, result, today=FRIDAY)

    assert [w["type"] for w in result.warnings] == ["FILE_MISSING", "FILE_UNREADABLE"]
    # a missing list is not a failure, an unreadable one is
    assert result.failed == 1


def test_stock_master_without_any_list_fails(db_session, seed):
    feeds = FakeFeeds(lists={EQUITY_LIST_URL: failure(EQUITY_LIST_URL)})
    with pytest.raises(MarketDataDownloadError, match="no equity list could be read"):
        StockSyncService.run_master(db_session, feeds, JobResult(), today=FRIDAY)


def test_stock_master_sector_list_is_optional(db_session, seed):
    feeds = FakeFeeds(
        lists={EQUITY_LIST_URL: fixture_text("nse_equity_list.csv")},
        sectors={SECTOR_LIST_URL: failure(SECTOR_LIST_URL), "https://nse.test/none.csv": None},
    )
    result = JobResult()
    StockSyncService.run_master(db_session, feeds, result, today=FRIDAY)
    assert result.failed == 0
    assert [w["type"] for w in result.warnings] == ["DOWNLOAD_FAILED", "FILE_MISSING"]
    assert by_code(db_session, "STOCK")["TCS"].sector is None


# -----------------------------
# STOCK_DAILY
# -----------------------------
def bhavcopies(day=FRIDAY, nse=True, bse=True):
    copies = {}
    if nse:
        copies[("NSE", day)] = fixture_text("nse_bhavcopy_udiff.csv")
    if bse:
        copies[("BSE", day)] = fixture_text("bse_bhavcopy_udiff.csv")
    return copies


def test_stock_daily_prices_of_both_exchanges(db_session, seed):
    result = JobResult()
    StockSyncService.run_daily(db_session, FakeFeeds(bhavcopies=bhavcopies()), result, today=FRIDAY)

    stocks = by_code(db_session, "STOCK")
    # NSE rows (6 shares) + the BSE only stock; TCS / INFY are one master each
    assert sorted(stocks) == ["512345", "INFY", "NEWCO", "NIFTYBEES", "RELIANCE", "SMEX", "TCS"]
    assert (result.rows_read, result.prices_upserted, result.masters_created) == (9, 9, 7)
    assert result.data_date == FRIDAY
    assert result.failed == 0

    tcs = stocks["TCS"]
    assert (tcs.bse_code, tcs.bse_group, tcs.exchange) == ("532540", "A", "NSE")
    assert (tcs.last_price, tcs.previous_close, tcs.price_source) == (D("3450.55"), D("3420.10"), "NSE")
    nse, bse = prices_of(db_session, tcs, "NSE")[FRIDAY], prices_of(db_session, tcs, "BSE")[FRIDAY]
    assert (nse.open, nse.high, nse.low, nse.volume) == (D("3425.00"), D("3460.00"), D("3410.00"), 1250000)
    assert bse.close == D("3451.00")

    bse_only = stocks["512345"]
    assert (bse_only.exchange, bse_only.data_source, bse_only.last_price) == ("BSE", "BSE", D("45.50"))


def test_stock_daily_prices_a_stock_from_its_chosen_exchange(db_session, seed):
    tcs = add_master(
        db_session, "STOCK", "TCS", isin="INE467B01029", nse_symbol="TCS", bse_code="532540",
        data_source="NSE", exchange="BSE",
    )
    StockSyncService.run_daily(db_session, FakeFeeds(bhavcopies=bhavcopies()), JobResult(), today=FRIDAY)
    assert (tcs.last_price, tcs.price_source, tcs.exchange) == (D("3451.00"), "BSE", "BSE")


def test_stock_daily_catches_up_the_days_missed(db_session, seed):
    tcs = add_master(db_session, "STOCK", "TCS", isin="INE467B01029", nse_symbol="TCS", data_source="NSE", exchange="NSE")
    db_session.add(InvestmentPriceHistory(investment_id=tcs.id, market="NSE", price_date=date(2025, 6, 10), close=D("3300"), source="NSE"))
    db_session.add(InvestmentPriceHistory(investment_id=tcs.id, market="BSE", price_date=date(2025, 6, 13), close=D("3300"), source="BSE"))
    db_session.commit()
    copies = {("NSE", date(2025, 6, 12)): fixture_text("nse_bhavcopy_legacy.csv").replace("01-JUL-2024", "12-JUN-2025"), **bhavcopies(bse=False)}
    feeds = FakeFeeds(bhavcopies=copies)

    result = JobResult()
    StockSyncService.run_daily(db_session, feeds, result, today=date(2025, 6, 16))

    asked = [call[1:] for call in feeds.calls if call[0] == "bhavcopy"]
    # NSE: Wed 11, Thu 12, Fri 13, Mon 16 / BSE: Mon 16 only (13 loaded)
    assert asked == [
        ("NSE", date(2025, 6, 11)), ("NSE", date(2025, 6, 12)), ("NSE", FRIDAY), ("NSE", date(2025, 6, 16)),
        ("BSE", date(2025, 6, 16)),
    ]
    assert sorted(prices_of(db_session, tcs, "NSE")) == [date(2025, 6, 10), date(2025, 6, 12), FRIDAY]
    # the latest day of each exchange is missing (not published yet) -> PARTIAL, tried again
    assert result.failed == 2
    missing = [w for w in result.warnings if w["type"] == "FILE_MISSING"]
    assert [w["day"] for w in missing] == ["2025-06-11", "2025-06-16", "2025-06-16"]
    assert result.data_date == FRIDAY


def test_stock_daily_for_chosen_days(db_session, seed):
    feeds = FakeFeeds(bhavcopies=bhavcopies())
    result = JobResult()
    StockSyncService.run_daily(db_session, feeds, result, today=date(2025, 6, 20), days=[FRIDAY, date(2025, 6, 12)])
    assert result.prices_upserted == 9
    # a day asked for that has no file is not a failure
    assert result.failed == 0


def test_stock_daily_download_and_format_errors(db_session, seed):
    feeds = FakeFeeds(bhavcopies={("NSE", FRIDAY): failure(), ("BSE", FRIDAY): "A,B\n1,2\n"})
    result = JobResult()
    StockSyncService.run_daily(db_session, feeds, result, today=FRIDAY)
    assert [w["type"] for w in result.warnings] == ["DOWNLOAD_FAILED", "FILE_UNREADABLE"]
    assert result.failed == 2
    assert result.data_date is None


def test_stock_daily_sets_stocks_not_seen_inactive(db_session, seed):
    old = add_master(
        db_session, "STOCK", "GONE", isin="INE000G01011", nse_symbol="GONE", data_source="NSE",
        last_synced_at=datetime(2025, 4, 1, tzinfo=timezone.utc),
    )
    result = JobResult()
    StockSyncService.run_daily(db_session, FakeFeeds(bhavcopies=bhavcopies()), result, today=FRIDAY)
    assert old.is_active is False
    assert result.masters_deactivated == 1


def test_stock_daily_nothing_loaded(db_session, seed):
    result = JobResult()
    StockSyncService.run_daily(db_session, FakeFeeds(), result, today=date(2025, 6, 14))
    # Saturday: Friday is asked for, on both exchanges
    assert result.prices_upserted == 0
    assert result.failed == 2


def test_load_bhavcopy_without_creating_masters(db_session, seed):
    from app.services.master_sync_service import MasterSyncService

    tcs = add_master(db_session, "STOCK", "TCS", isin="INE467B01029", nse_symbol="TCS", data_source="NSE")
    result = JobResult()
    priced = StockSyncService.load_bhavcopy(
        db_session, FakeFeeds(bhavcopies=bhavcopies()), MasterSyncService.load_index(db_session),
        "NSE", FRIDAY, result, create_masters=False,
    )
    assert priced == {tcs.id: FRIDAY}
    assert len(by_code(db_session, "STOCK")) == 1


def test_load_bhavcopy_missing_without_warning(db_session, seed):
    from app.services.master_sync_service import MasterSyncService

    result = JobResult()
    loaded = StockSyncService.load_bhavcopy(
        db_session, FakeFeeds(), MasterSyncService.load_index(db_session), "NSE", FRIDAY, result, warn_missing=False,
    )
    assert loaded is None
    assert result.warnings == []


def test_stock_master_then_daily(db_session, seed):
    """The usual order: lists first, the bhavcopy then prices the listed stocks."""
    StockSyncService.run_master(db_session, FakeFeeds(lists=stock_lists(), sectors=sector_lists()), JobResult(), today=FRIDAY)
    result = JobResult()
    StockSyncService.run_daily(db_session, FakeFeeds(bhavcopies=bhavcopies()), result, today=FRIDAY)

    stocks = by_code(db_session, "STOCK")
    # NEWCO (not in the lists yet) and the BSE only stock are added by the bhavcopy
    assert result.masters_created == 2
    assert stocks["TCS"].name == "Tata Consultancy Services Limited"
    assert stocks["NIFTYBEES"].last_price == D("281.25")


def test_mf_daily_without_any_nav(db_session, seed):
    """Every NAV N.A. (e.g. a holiday file): funds kept up to date, no price."""
    text = (
        "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\nPPFAS Mutual Fund\n"
        "122639;INF879O01027;-;Parag Parikh Flexi Cap Fund - Direct Plan - Growth;N.A.;13-Jun-2025\n"
    )
    result = JobResult()
    MutualFundSyncService.run_daily(db_session, FakeFeeds(nav_all=text), result, today=FRIDAY)
    assert (result.masters_created, result.prices_upserted, result.data_date) == (1, 0, None)
