"""
One-time history loads (app/services/market_data_backfill_service.py):
items of the load, resuming, retries of failed items, the limit per run,
funds held first, newest bhavcopies first, no master created from old
bhavcopies, history_from / latest prices.
"""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.models.investment_account import InvestmentAccount
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.market_data import InvestmentPriceHistory, MarketDataBackfillItem
from app.services.market_data_backfill_service import (
    MarketDataBackfillService,
    history_start,
    parse_stock_item_key,
    stock_item_key,
)
from app.services.market_data_run_service import JobResult, MarketDataRunService
from tests.market_data_fakes import FakeFeeds, failure, fixture_json, fixture_text

D = Decimal
TODAY = date(2025, 6, 16)


def add_master(db_session, investment_type, code, user_id=None, **values):
    master = InvestmentMaster(
        id=uuid.uuid4(), investment_type=investment_type, code=code, name=code,
        user_id=user_id, is_active=values.pop("is_active", True), **values,
    )
    db_session.add(master)
    db_session.commit()
    return master


def hold(db_session, master):
    account = InvestmentAccount(id=uuid.uuid4(), name=f"A {uuid.uuid4().hex[:4]}", account_type="MF", user_id=1)
    db_session.add(account)
    db_session.flush()
    db_session.add(InvestmentHolding(id=uuid.uuid4(), investment_account_id=account.id, investment_id=master.id, units=1, average_price=1, user_id=1))
    db_session.commit()


def items(db_session, job_type):
    return {
        item.item_key: item
        for item in db_session.query(MarketDataBackfillItem).filter_by(job_type=job_type)
    }


def test_history_start_and_item_keys():
    assert history_start(date(2025, 6, 16), 5) == date(2020, 6, 16)
    assert history_start(date(2024, 2, 29), 1) == date(2023, 2, 28)
    assert stock_item_key("NSE", date(2024, 7, 8)) == "NSE:2024-07-08"
    assert parse_stock_item_key("BSE:2024-07-08") == ("BSE", date(2024, 7, 8))


def test_new_items_only_are_added(db_session, seed):
    assert MarketDataBackfillService.add_items(db_session, "MF_BACKFILL", ["1", "2", "2"]) == 2
    first = items(db_session, "MF_BACKFILL")["1"]
    first.status, first.done_at = "DONE", datetime.now(timezone.utc)
    db_session.commit()

    assert MarketDataBackfillService.add_items(db_session, "MF_BACKFILL", ["1", "3"]) == 1
    assert items(db_session, "MF_BACKFILL")["1"].status == "DONE"


# -----------------------------
# MF_BACKFILL
# -----------------------------
@pytest.fixture()
def funds(db_session, seed):
    held = add_master(db_session, "MF", "122639", amfi_code="122639")
    other = add_master(db_session, "MF", "119598", amfi_code="119598")
    add_master(db_session, "MF", "100001", amfi_code="100001", is_active=False)
    add_master(db_session, "MF", "120503", amfi_code="120503", user_id=1)
    add_master(db_session, "MF", "NOCODE")
    hold(db_session, held)
    return {"held": held, "other": other}


def test_fund_codes_held_first(db_session, funds):
    # inactive, private and code-less funds are not loaded
    assert MarketDataBackfillService.fund_codes(db_session) == ["122639", "119598"]


def test_fund_history_load(db_session, funds):
    feeds = FakeFeeds(schemes={"122639": fixture_json("mfapi_122639.json"), "119598": failure()})
    result = JobResult()
    MarketDataBackfillService.run_funds(db_session, feeds, result, years=5, today=TODAY)

    # held fund first, a pause between two downloads
    assert [call[1] for call in feeds.calls] == ["122639", "119598"]
    assert feeds.pauses == 1

    fund = funds["held"]
    # 5 years from 16 Jun 2025: the 2019 NAV is left out
    loaded = {p.price_date: (p.close, p.source) for p in db_session.query(InvestmentPriceHistory).filter_by(investment_id=fund.id)}
    assert loaded == {
        date(2025, 6, 9): (D("84.10000"), "MFAPI"),
        date(2025, 6, 12): (D("84.90000"), "MFAPI"),
        date(2025, 6, 13): (D("85.12340"), "MFAPI"),
    }
    assert fund.history_from == date(2025, 6, 9)
    # no price yet: the latest of the history
    assert (fund.last_price, fund.price_source) == (D("85.12340"), "MFAPI")

    done = items(db_session, "MF_BACKFILL")
    assert (done["122639"].status, done["122639"].rows_loaded, done["122639"].attempts) == ("DONE", 3, 1)
    assert done["122639"].done_at is not None
    assert (done["119598"].status, done["119598"].attempts, done["119598"].done_at) == ("FAILED", 1, None)
    assert "HTTP 503" in done["119598"].last_error

    assert (result.rows_read, result.prices_upserted, result.failed) == (4, 3, 1)
    assert result.warnings[0]["type"] == "ITEM_FAILED"
    assert result.data_date == TODAY


def test_fund_history_keeps_the_amfi_navs(db_session, funds):
    fund = funds["held"]
    day = date(2025, 6, 13)
    db_session.add(InvestmentPriceHistory(investment_id=fund.id, market="NAV", price_date=day, close=D("85.1234"), source="AMFI"))
    fund.last_price, fund.last_price_date, fund.price_source = D("85.1234"), day, "AMFI"
    db_session.commit()

    feeds = FakeFeeds(schemes={"122639": fixture_json("mfapi_122639.json")})
    MarketDataBackfillService.run_funds(db_session, feeds, JobResult(), years=5, today=TODAY, limit=1)

    price = db_session.query(InvestmentPriceHistory).filter_by(investment_id=fund.id, price_date=day).one()
    assert price.source == "AMFI"
    assert fund.price_source == "AMFI"


def test_fund_history_resumes_and_retries(db_session, funds, monkeypatch):
    monkeypatch.setattr("app.services.market_data_backfill_service.BACKFILL_MAX_ATTEMPTS", 2)
    feeds = FakeFeeds(schemes={"122639": fixture_json("mfapi_122639.json"), "119598": failure()})
    MarketDataBackfillService.run_funds(db_session, feeds, JobResult(), today=TODAY)

    feeds.calls.clear()
    MarketDataBackfillService.run_funds(db_session, feeds, JobResult(), today=TODAY)
    # done items are not loaded again; the failed one is tried again
    assert feeds.calls == [("mfapi", "119598")]
    assert items(db_session, "MF_BACKFILL")["119598"].attempts == 2

    feeds.calls.clear()
    MarketDataBackfillService.run_funds(db_session, feeds, JobResult(), today=TODAY)
    # attempts used up
    assert feeds.calls == []


def test_fund_history_limit(db_session, funds):
    feeds = FakeFeeds(schemes={"122639": fixture_json("mfapi_122639.json")})
    MarketDataBackfillService.run_funds(db_session, feeds, JobResult(), limit=1, today=TODAY)
    assert feeds.calls == [("mfapi", "122639")]
    assert items(db_session, "MF_BACKFILL")["119598"].status == "PENDING"


def test_fund_without_history_is_skipped(db_session, funds):
    feeds = FakeFeeds(schemes={"122639": {"meta": {"scheme_code": 122639}, "data": []}})
    result = JobResult()
    MarketDataBackfillService.run_funds(db_session, feeds, result, today=TODAY)
    loaded = items(db_session, "MF_BACKFILL")
    assert (loaded["122639"].status, loaded["122639"].last_error) == ("SKIPPED", "No NAV history.")
    # unknown code at MFapi (None) too
    assert loaded["119598"].status == "SKIPPED"
    assert result.failed == 0


def test_item_of_a_fund_no_longer_shared_is_skipped(db_session, funds):
    MarketDataBackfillService.add_items(db_session, "MF_BACKFILL", ["555555"])
    feeds = FakeFeeds()
    MarketDataBackfillService.run_funds(db_session, feeds, JobResult(), today=TODAY)
    assert items(db_session, "MF_BACKFILL")["555555"].status == "SKIPPED"
    assert ("mfapi", "555555") not in feeds.calls


def test_run_is_kept_alive_while_loading(db_session, funds):
    run = MarketDataRunService.start(db_session, "MF_BACKFILL", "CLI")
    before = run.updated_at
    feeds = FakeFeeds(schemes={"122639": fixture_json("mfapi_122639.json")})
    MarketDataBackfillService.run_funds(db_session, feeds, JobResult(), run=run, today=TODAY)
    assert run.updated_at >= before
    assert {item.run_id for item in items(db_session, "MF_BACKFILL").values()} == {run.id}


# -----------------------------
# STOCK_BACKFILL
# -----------------------------
def test_stock_items_are_the_weekdays_on_both_exchanges():
    keys = MarketDataBackfillService.stock_keys(date(2025, 6, 16), 1)
    assert keys[:2] == ["NSE:2024-06-17", "BSE:2024-06-17"]
    # up to the weekday before today
    assert keys[-2:] == ["NSE:2025-06-13", "BSE:2025-06-13"]
    assert not any(key.endswith(("2024-06-22", "2024-06-23")) for key in keys)


@pytest.fixture()
def stocks(db_session, seed):
    tcs = add_master(db_session, "STOCK", "TCS", isin="INE467B01029", nse_symbol="TCS", bse_code="532540", data_source="NSE", exchange="NSE")
    bse_only = add_master(db_session, "STOCK", "512345", isin="INE123X01010", bse_code="512345", data_source="BSE", exchange="BSE")
    return {"tcs": tcs, "bse_only": bse_only}


def test_stock_history_load(db_session, stocks):
    friday, thursday = date(2025, 6, 13), date(2025, 6, 12)
    feeds = FakeFeeds(bhavcopies={
        ("NSE", friday): fixture_text("nse_bhavcopy_udiff.csv"),
        ("BSE", friday): fixture_text("bse_bhavcopy_udiff.csv"),
        ("BSE", thursday): failure(),
    })
    result = JobResult()
    MarketDataBackfillService.run_stocks(db_session, feeds, result, years=1, today=TODAY, limit=4)

    # newest first, NSE before BSE
    assert [call[1:] for call in feeds.calls] == [("NSE", friday), ("BSE", friday), ("NSE", thursday), ("BSE", thursday)]
    loaded = items(db_session, "STOCK_BACKFILL")
    assert (loaded["NSE:2025-06-13"].status, loaded["NSE:2025-06-13"].rows_loaded) == ("DONE", 1)
    assert (loaded["BSE:2025-06-13"].status, loaded["BSE:2025-06-13"].rows_loaded) == ("DONE", 2)
    # no bhavcopy: a holiday
    assert (loaded["NSE:2025-06-12"].status, loaded["NSE:2025-06-12"].last_error) == ("SKIPPED", "No bhavcopy (holiday).")
    assert loaded["BSE:2025-06-12"].status == "FAILED"
    assert "HTTP 503" in loaded["BSE:2025-06-12"].last_error
    assert loaded["NSE:2025-06-11"].status == "PENDING"

    # only the stocks already in the master list
    assert db_session.query(InvestmentMaster).count() == 2
    tcs = stocks["tcs"]
    assert (tcs.last_price, tcs.history_from) == (D("3450.55"), friday)
    assert stocks["bse_only"].last_price == D("45.50")
    assert result.failed == 1
    # holidays are not warned about
    assert [w["type"] for w in result.warnings] == ["DOWNLOAD_FAILED"]


def test_stock_history_keeps_the_latest_price(db_session, stocks):
    tcs = stocks["tcs"]
    tcs.last_price, tcs.last_price_date, tcs.price_source = D("3500"), date(2025, 6, 16), "NSE"
    db_session.commit()
    feeds = FakeFeeds(bhavcopies={("NSE", date(2025, 6, 13)): fixture_text("nse_bhavcopy_udiff.csv")})
    MarketDataBackfillService.run_stocks(db_session, feeds, JobResult(), years=1, today=TODAY, limit=1)
    assert (tcs.last_price, tcs.last_price_date) == (D("3500"), date(2025, 6, 16))


def test_stock_history_only_within_the_years_asked(db_session, stocks):
    MarketDataBackfillService.add_items(db_session, "STOCK_BACKFILL", ["NSE:2015-01-05"])
    feeds = FakeFeeds()
    MarketDataBackfillService.run_stocks(db_session, feeds, JobResult(), years=1, today=TODAY, limit=2)
    assert ("bhavcopy", "NSE", date(2015, 1, 5)) not in feeds.calls
    assert items(db_session, "STOCK_BACKFILL")["NSE:2015-01-05"].status == "PENDING"


def test_stock_history_item_error_is_kept_on_the_item(db_session, stocks, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("database hiccup")

    monkeypatch.setattr("app.services.stock_sync_service.StockSyncService.load_bhavcopy", broken)
    result = JobResult()
    MarketDataBackfillService.run_stocks(db_session, FakeFeeds(), result, years=1, today=TODAY, limit=1)

    item = items(db_session, "STOCK_BACKFILL")["NSE:2025-06-13"]
    assert (item.status, item.last_error) == ("FAILED", "RuntimeError: database hiccup")
    assert result.warnings[0]["type"] == "ITEM_FAILED"


def test_fund_item_error_is_kept_on_the_item(db_session, funds, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("database hiccup")

    monkeypatch.setattr("app.services.price_history_service.PriceHistoryService.upsert", broken)
    feeds = FakeFeeds(schemes={"122639": fixture_json("mfapi_122639.json")})
    result = JobResult()
    MarketDataBackfillService.run_funds(db_session, feeds, result, today=TODAY, limit=1)
    item = items(db_session, "MF_BACKFILL")["122639"]
    assert (item.status, item.last_error) == ("FAILED", "RuntimeError: database hiccup")
    assert result.failed == 1


def test_stock_history_without_a_limit_loads_every_day(db_session, stocks):
    feeds = FakeFeeds(bhavcopies={("NSE", date(2025, 6, 13)): fixture_text("nse_bhavcopy_udiff.csv")})
    result = JobResult()
    MarketDataBackfillService.run_stocks(db_session, feeds, result, years=1, today=TODAY)

    loaded = items(db_session, "STOCK_BACKFILL")
    assert {item.status for item in loaded.values()} == {"DONE", "SKIPPED"}
    assert len(feeds.calls) == len(loaded) == len(MarketDataBackfillService.stock_keys(TODAY, 1))
    assert feeds.pauses == len(loaded) - 1
    assert result.failed == 0
