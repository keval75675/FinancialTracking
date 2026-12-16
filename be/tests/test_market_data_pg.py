"""
Market data on PostgreSQL - the schema of database/market_data.sql and
database/market_data_holding_prices.sql with the services / API on it:
price upserts (ON CONFLICT ... WHERE), latest prices (window query),
the daily jobs with merges under the unique indexes, the master list
search and the holdings valued from the master.

Skipped unless TEST_POSTGRES_URL is set (see test_market_data_db_script.py).
"""
import os
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text

from app.database import Base
from app.models.investment_account import InvestmentAccount
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.market_data import InvestmentPriceHistory, MarketDataSyncRun
from app.routes import market_data as market_data_routes
from app.services.market_data_run_service import JobResult
from app.services.mutual_fund_sync_service import MutualFundSyncService
from app.services.price_history_service import PriceHistoryService
from app.services.stock_sync_service import StockSyncService
from tests.market_data_fakes import FakeFeeds, fixture_text
from tests.test_market_data_db_script import BEFORE_FEATURE, SCRIPT, run_sql_file

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL not set - PostgreSQL script tests skipped",
)

D = Decimal
FRIDAY = date(2025, 6, 13)
HOLDING_SCRIPT = SCRIPT.parent / "market_data_holding_prices.sql"


@pytest.fixture()
def engine():
    """Temporary schema: the tables before the feature + both scripts."""
    schema = f"market_data_pg_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(POSTGRES_URL, connect_args={"options": f"-csearch_path={schema}"})
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(BEFORE_FEATURE)
        run_sql_file(engine, SCRIPT)
        run_sql_file(engine, HOLDING_SCRIPT)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture()
def db(engine, seed, db_session):
    return db_session


def add_master(db, investment_type, code, user_id=None, **values):
    master = InvestmentMaster(
        id=uuid.uuid4(), investment_type=investment_type, code=code,
        name=values.pop("name", code), user_id=user_id, is_active=True, **values,
    )
    db.add(master)
    db.commit()
    return master


def row(master, day, close, source, market="NAV", **values):
    return PriceHistoryService.price_row(master.id, market, day, D(close), source, **values)


# -----------------------------
# Prices
# -----------------------------
def test_upsert_keeps_the_most_trusted_price(db):
    fund = add_master(db, "MF", "122639")
    assert PriceHistoryService.upsert(db, [row(fund, FRIDAY, "80", "CAS")]) == 1
    assert PriceHistoryService.upsert(db, [row(fund, FRIDAY, "85.12", "AMFI")]) == 1
    assert PriceHistoryService.upsert(db, [row(fund, FRIDAY, "1", "MFAPI")]) == 0
    db.commit()
    price = db.query(InvestmentPriceHistory).one()
    assert (price.close, price.source) == (D("85.120000"), "AMFI")
    assert price.updated_at >= price.created_at


def test_upsert_of_duplicates_in_one_statement(db):
    """PostgreSQL refuses to update a row twice in one statement - deduplicated first."""
    fund = add_master(db, "MF", "122639")
    rows = [row(fund, FRIDAY, "80", "CAS"), row(fund, FRIDAY, "85", "AMFI")]
    assert PriceHistoryService.upsert(db, rows) == 1


def test_latest_price_window_query(db):
    stock = add_master(db, "STOCK", "TCS", exchange="NSE", nse_symbol="TCS")
    PriceHistoryService.upsert(db, [
        row(stock, date(2025, 6, 11), "3300", "NSE", "NSE"),
        row(stock, date(2025, 6, 12), "3400", "NSE", "NSE"),
        row(stock, FRIDAY, "3450.55", "NSE", "NSE"),
        row(stock, FRIDAY, "3451", "BSE", "BSE"),
    ])
    assert PriceHistoryService.refresh_latest(db, [stock.id], since=date(2025, 6, 1)) == 1
    db.commit()
    assert (stock.last_price, stock.previous_close, stock.price_source) == (D("3450.55"), D("3400"), "NSE")


# -----------------------------
# Daily jobs under the unique indexes
# -----------------------------
def test_mf_daily_merges_duplicates(db):
    account = InvestmentAccount(id=uuid.uuid4(), name="Folios", account_type="MF", user_id=1)
    db.add(account)
    db.flush()
    cas = add_master(db, "MF", "122639", amfi_code="122639", data_source="CAS")
    private = add_master(db, "MF", "MYPPFAS", user_id=1, isin="INF879O01027")
    db.add(InvestmentHolding(id=uuid.uuid4(), investment_account_id=account.id, investment_id=private.id, units=D("10"), average_price=D("50"), invested_amount=D("500"), user_id=1))
    db.commit()

    result = JobResult()
    MutualFundSyncService.run_daily(db, FakeFeeds(nav_all=fixture_text("navall.txt")), result, today=FRIDAY)

    assert result.masters_merged == 1
    holding = db.query(InvestmentHolding).one()
    assert holding.investment_id == cas.id
    assert (cas.data_source, cas.last_price) == ("AMFI", D("85.123400"))
    assert db.query(InvestmentMaster).filter_by(amfi_code="122639").count() == 1


def test_stock_daily_moves_a_reused_symbol(db):
    old = add_master(db, "STOCK", "TCS", nse_symbol="TCS", isin="INE000OLD011", data_source="NSE")
    feeds = FakeFeeds(bhavcopies={("NSE", FRIDAY): fixture_text("nse_bhavcopy_udiff.csv"), ("BSE", FRIDAY): fixture_text("bse_bhavcopy_udiff.csv")})

    StockSyncService.run_daily(db, feeds, JobResult(), today=FRIDAY)

    db.expire_all()
    assert db.get(InvestmentMaster, old.id).nse_symbol is None
    tcs = db.query(InvestmentMaster).filter_by(nse_symbol="TCS").one()
    assert (tcs.isin, tcs.bse_code, tcs.last_price) == ("INE467B01029", "532540", D("3450.550000"))


def test_merge_conflict_on_postgresql(db):
    tcs = add_master(db, "STOCK", "TCS", nse_symbol="TCS", isin="INE467B01029", data_source="NSE", exchange="NSE")
    cas = add_master(db, "STOCK", "532540", bse_code="532540", isin="INE467B01029", data_source="CAS")
    account = InvestmentAccount(id=uuid.uuid4(), name="Demat", account_type="STOCK", user_id=1)
    db.add(account)
    db.flush()
    for master in (tcs, cas):
        db.add(InvestmentHolding(id=uuid.uuid4(), investment_account_id=account.id, investment_id=master.id, units=D("1"), average_price=D("1"), user_id=1))
    db.commit()
    feeds = FakeFeeds(bhavcopies={("BSE", FRIDAY): fixture_text("bse_bhavcopy_udiff.csv")})

    result = JobResult()
    StockSyncService.run_daily(db, feeds, result, today=FRIDAY, days=[FRIDAY])

    assert result.conflicts == 1
    db.expire_all()
    assert db.get(InvestmentMaster, tcs.id).bse_code == "532540"
    assert db.get(InvestmentMaster, cas.id).bse_code is None


# -----------------------------
# API
# -----------------------------
def test_search_and_lookup_on_postgresql(client, db):
    add_master(db, "STOCK", "TCS", name="Tata Consultancy Services", nse_symbol="TCS", exchange="NSE", data_source="NSE", last_price=D("3450"), last_price_date=FRIDAY, price_source="NSE")
    add_master(db, "STOCK", "TCSX", name="TCS Extra", nse_symbol="TCSX", exchange="NSE", data_source="NSE")
    add_master(db, "STOCK", "ABC", name="Allied tcs", nse_symbol="ABC", exchange="NSE", data_source="NSE")

    body = client.get("/investments/search", params={"search": "TcS", "sort_by": "last_price", "sort_order": "desc"}).json()
    assert body["total"] == 3
    assert body["items"][0]["name"] == "Tata Consultancy Services"

    names = [item["name"] for item in client.get("/investments/lookup", params={"q": "tcs"}).json()]
    assert names == ["Tata Consultancy Services", "TCS Extra", "Allied tcs"]


def test_refresh_on_postgresql(client, db, engine):
    feeds = FakeFeeds(nav_all=fixture_text("navall.txt"))
    client.app.dependency_overrides[market_data_routes.get_feeds] = lambda: feeds

    response = client.post("/market-data/sync", json={"job_type": "MF_DAILY"})
    assert response.status_code == 202
    assert client.post("/market-data/sync", json={"job_type": "MF_DAILY"}).status_code == 202

    db.expire_all()
    statuses = [run.status for run in db.query(MarketDataSyncRun).order_by(MarketDataSyncRun.started_at)]
    assert statuses == ["SUCCESS", "SUCCESS"]
    assert db.query(InvestmentMaster).filter_by(data_source="AMFI").count() == 7


def test_holding_valued_from_the_master_on_postgresql(client, db):
    account = InvestmentAccount(id=uuid.uuid4(), name="Folios", account_type="MF", user_id=1)
    db.add(account)
    db.commit()
    fund = add_master(db, "MF", "122639", amc_name="PPFAS", last_price=D("60"), last_price_date=FRIDAY, previous_close=D("59.5"), price_source="AMFI")

    created = client.post("/investment-holdings", json={
        "investment_account_id": str(account.id), "investment_id": str(fund.id), "units": "100.5", "average_price": "50",
    })

    assert created.status_code == 200, created.text
    assert (created.json()["current_value"], created.json()["day_change"]) == ("6030.00", "50.25")
    stored = db.query(InvestmentHolding).one()
    assert (stored.current_price, stored.current_value) == (None, None)
