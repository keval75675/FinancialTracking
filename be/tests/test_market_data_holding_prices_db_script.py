"""
Runs database/market_data_holding_prices.sql (and its rollback) on a real
PostgreSQL database: fund / stock prices move from the holdings to the
master (latest holding price, MIGRATION source, market of the master),
MF / STOCK holdings keep no price, other types are untouched, and the
API values the holdings as before.

Skipped unless TEST_POSTGRES_URL is set (see test_market_data_db_script.py).
"""
import os
import uuid
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text

from app.database import Base
from tests.test_market_data_db_script import BEFORE_FEATURE, SCRIPT, run_sql, run_sql_file

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL not set - PostgreSQL script tests skipped",
)

D = Decimal
HOLDING_SCRIPT = SCRIPT.parent / "market_data_holding_prices.sql"
HOLDING_ROLLBACK = SCRIPT.parent / "market_data_holding_prices_rollback.sql"
MARKET_DATA_ROLLBACK = SCRIPT.parent / "market_data_rollback.sql"

# Holdings as stored by the previous application version: NOT NULL price
# columns (a database created by an older model)
OLD_HOLDINGS = """
    UPDATE investment_holdings SET current_price = 0 WHERE current_price IS NULL;
    ALTER TABLE investment_holdings ALTER COLUMN current_price SET NOT NULL;
"""


@contextmanager
def temp_schema(with_market_data=True):
    schema = f"holding_prices_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(POSTGRES_URL, connect_args={"options": f"-csearch_path={schema}"})
    try:
        Base.metadata.create_all(engine)
        run_sql(engine, BEFORE_FEATURE + OLD_HOLDINGS)
        if with_market_data:
            run_sql_file(engine, SCRIPT)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture()
def engine():
    """Overrides the SQLite engine: market_data.sql applied, holding script NOT run."""
    with temp_schema() as engine:
        yield engine


@pytest.fixture()
def seed(seed, db_session):
    db_session.close()
    return seed


def execute(engine, sql, **params):
    with engine.begin() as connection:
        connection.execute(text(sql), params)


def rows(engine, sql, **params):
    with engine.connect() as connection:
        return connection.execute(text(sql), params).mappings().all()


def scalar(engine, sql, **params):
    with engine.connect() as connection:
        return connection.execute(text(sql), params).scalar()


def add_user_and_account(engine):
    execute(engine, "INSERT INTO users (id, email, password_hash) VALUES (1, 'me@test.com', 'x')")
    account_id = str(uuid.uuid4())
    execute(engine, "INSERT INTO investment_accounts (id, name, account_type, user_id) VALUES (:id, 'Demat', 'STOCK', 1)", id=account_id)
    return account_id


def add_master(engine, investment_type, code, **values):
    master = {"id": str(uuid.uuid4()), "investment_type": investment_type, "code": code, "name": code, "is_active": True, **values}
    columns = ", ".join(master)
    params = ", ".join(f":{key}" for key in master)
    execute(engine, f"INSERT INTO investment_master ({columns}) VALUES ({params})", **master)
    return master["id"]


def add_holding(engine, account_id, master_id, units, average, price, last_updated):
    holding_id = str(uuid.uuid4())
    invested = D(units) * D(average)
    value = D(units) * D(price)
    execute(
        engine,
        """
        INSERT INTO investment_holdings
            (id, investment_account_id, investment_id, holding_type, units, average_price,
             current_price, invested_amount, current_value, profit_loss, profit_percentage,
             last_updated, user_id)
        VALUES (:id, :account, :master, 'CURRENT', :units, :average, :price, :invested,
                :value, :profit, 0, :last_updated, 1)
        """,
        id=holding_id, account=account_id, master=master_id, units=D(units), average=D(average),
        price=D(price), invested=invested, value=value, profit=value - invested, last_updated=last_updated,
    )
    return holding_id


def holding(engine, holding_id):
    return rows(engine, "SELECT * FROM investment_holdings WHERE id = :id", id=holding_id)[0]


def master(engine, master_id):
    return rows(engine, "SELECT * FROM investment_master WHERE id = :id", id=master_id)[0]


@pytest.fixture()
def data(engine):
    account = add_user_and_account(engine)
    fund = add_master(engine, "MF", "122639")
    nse_stock = add_master(engine, "STOCK", "TCS", exchange="NSE")
    bse_stock = add_master(engine, "STOCK", "512345", exchange="XYZ", bse_code="512345")
    unknown_stock = add_master(engine, "STOCK", "OLD")
    priced = add_master(
        engine, "MF", "119598", last_price=D("95.6"), last_price_date=date(2025, 6, 13), price_source="AMFI",
    )
    gold = add_master(engine, "GOLD", "GOLD24K")
    other_account = str(uuid.uuid4())
    execute(engine, "INSERT INTO investment_accounts (id, name, account_type, user_id) VALUES (:id, 'Folios', 'MF', 1)", id=other_account)
    return {
        "fund": fund,
        "nse_stock": nse_stock,
        "bse_stock": bse_stock,
        "unknown_stock": unknown_stock,
        "priced": priced,
        "gold": gold,
        "holdings": {
            "fund_old": add_holding(engine, account, fund, "10", "50", "55", datetime(2025, 1, 1)),
            "fund_new": add_holding(engine, other_account, fund, "100.5", "50", "60", datetime(2025, 3, 31, 18, 0)),
            "nse": add_holding(engine, account, nse_stock, "5", "3000", "3450.55", datetime(2025, 6, 13)),
            "bse": add_holding(engine, account, bse_stock, "100", "40", "45.5", datetime(2025, 6, 12)),
            "unknown": add_holding(engine, account, unknown_stock, "1", "10", "12", datetime(2025, 6, 1)),
            "priced": add_holding(engine, account, priced, "2", "90", "99", datetime(2025, 6, 14)),
            "sold": add_holding(engine, other_account, priced, "0", "90", "0", datetime(2025, 6, 1)),
            "gold": add_holding(engine, account, gold, "10", "6000", "8500", datetime(2025, 5, 1)),
        },
    }


def test_script_refuses_a_database_without_market_data():
    with temp_schema(with_market_data=False) as engine:
        with pytest.raises(Exception, match="run database/market_data.sql first"):
            run_sql_file(engine, HOLDING_SCRIPT)


def test_latest_holding_price_goes_to_the_master(engine, data):
    run_sql_file(engine, HOLDING_SCRIPT)

    fund = master(engine, data["fund"])
    # the most recently updated holding
    assert (fund["last_price"], fund["last_price_date"], fund["price_source"]) == (D("60"), date(2025, 3, 31), "MIGRATION")
    assert fund["previous_close"] is None
    assert master(engine, data["nse_stock"])["last_price"] == D("3450.55")

    history = {
        str(r["investment_id"]): (r["market"], r["price_date"], r["close"], r["source"])
        for r in rows(engine, "SELECT * FROM investment_price_history")
    }
    assert history == {
        data["fund"]: ("NAV", date(2025, 3, 31), D("60"), "MIGRATION"),
        data["nse_stock"]: ("NSE", date(2025, 6, 13), D("3450.55"), "MIGRATION"),
        # exchange not NSE / BSE: its BSE code
        data["bse_stock"]: ("BSE", date(2025, 6, 12), D("45.5"), "MIGRATION"),
        # nothing known: NSE
        data["unknown_stock"]: ("NSE", date(2025, 6, 1), D("12"), "MIGRATION"),
    }


def test_a_master_price_is_kept(engine, data):
    run_sql_file(engine, HOLDING_SCRIPT)
    priced = master(engine, data["priced"])
    assert (priced["last_price"], priced["price_source"]) == (D("95.6"), "AMFI")


def test_fund_and_stock_holdings_keep_no_price(engine, data):
    run_sql_file(engine, HOLDING_SCRIPT)

    for key in ("fund_old", "fund_new", "nse", "bse", "unknown", "priced"):
        stored = holding(engine, data["holdings"][key])
        assert (stored["current_price"], stored["current_value"], stored["profit_loss"], stored["profit_percentage"]) == (None, None, None, None)
        assert stored["invested_amount"] > 0

    sold = holding(engine, data["holdings"]["sold"])
    assert sold["invested_amount"] == D("0")

    gold = holding(engine, data["holdings"]["gold"])
    assert (gold["current_price"], gold["current_value"]) == (D("8500"), D("85000"))


def test_price_columns_become_nullable(engine, data):
    run_sql_file(engine, HOLDING_SCRIPT)
    nullable = {
        r["column_name"]: r["is_nullable"]
        for r in rows(engine, """
            SELECT column_name, is_nullable FROM information_schema.columns
             WHERE table_schema = current_schema() AND table_name = 'investment_holdings'
               AND column_name IN ('current_price', 'current_value', 'profit_loss', 'profit_percentage')
        """)
    }
    assert set(nullable.values()) == {"YES"}
    comment = scalar(
        engine,
        "SELECT col_description('investment_holdings'::regclass, "
        "(SELECT attnum FROM pg_attribute WHERE attrelid = 'investment_holdings'::regclass AND attname = 'current_price'))",
    )
    assert "Empty for MF / STOCK" in comment


def test_script_can_run_again(engine, data):
    run_sql_file(engine, HOLDING_SCRIPT)
    # the market data moved on since
    execute(engine, "UPDATE investment_master SET last_price = 61, price_source = 'AMFI' WHERE id = :id", id=data["fund"])

    run_sql_file(engine, HOLDING_SCRIPT)

    assert master(engine, data["fund"])["last_price"] == D("61")
    assert scalar(engine, "SELECT COUNT(*) FROM investment_price_history") == 4


def test_rollback_puts_the_prices_back_on_the_holdings(engine, data):
    run_sql_file(engine, HOLDING_SCRIPT)
    execute(engine, "UPDATE investment_master SET last_price = 70, last_price_date = '2025-06-13' WHERE id = :id", id=data["fund"])

    run_sql_file(engine, HOLDING_ROLLBACK)
    run_sql_file(engine, HOLDING_ROLLBACK)

    fund_new = holding(engine, data["holdings"]["fund_new"])
    assert (fund_new["current_price"], fund_new["current_value"], fund_new["profit_loss"]) == (D("70"), D("7035.00"), D("2010.00"))
    assert fund_new["profit_percentage"] == D("40.00")
    assert fund_new["last_updated"] == datetime(2025, 6, 13)
    sold = holding(engine, data["holdings"]["sold"])
    assert (sold["current_value"], sold["profit_percentage"]) == (D("0.00"), D("0"))
    # other types untouched
    assert holding(engine, data["holdings"]["gold"])["current_price"] == D("8500")


def test_rollback_needs_the_master_prices(engine, data):
    run_sql_file(engine, HOLDING_SCRIPT)
    run_sql_file(engine, MARKET_DATA_ROLLBACK)
    with pytest.raises(Exception, match="run it before database/market_data_rollback.sql"):
        run_sql_file(engine, HOLDING_ROLLBACK)


def test_api_values_the_holdings_as_before(client, engine, seed):
    """
    Values stored on the holdings before the script = values the API works
    out from the master after it. (Between deploying this version and
    running the script, funds / stocks have no price - run both together.)
    """
    account = str(uuid.uuid4())
    execute(engine, "INSERT INTO investment_accounts (id, name, account_type, user_id) VALUES (:id, 'Demat 2', 'STOCK', 1)", id=account)
    fund = add_master(engine, "MF", "122639", amc_name="PPFAS")
    stock = add_master(engine, "STOCK", "TCS", exchange="NSE")
    add_holding(engine, account, fund, "100.5", "50", "60", datetime(2025, 6, 13))
    add_holding(engine, account, stock, "5", "3000", "3450.55", datetime(2025, 6, 13))
    before = {
        r["code"]: (r["current_value"], r["profit_loss"])
        for r in rows(engine, """
            SELECT m.code, h.current_value, h.profit_loss FROM investment_holdings h
              JOIN investment_master m ON m.id = h.investment_id
        """)
    }
    assert {h["investment_name"]: h["has_price"] for h in client.get("/investment-holdings").json()} == {"122639": False, "TCS": False}

    run_sql_file(engine, HOLDING_SCRIPT)

    after = {h["investment_name"]: h for h in client.get("/investment-holdings").json()}
    assert {name: (D(h["current_value"]), D(h["profit_loss"])) for name, h in after.items()} == {
        name: (D(value), D(profit)) for name, (value, profit) in before.items()
    }
    assert after["122639"]["price_source"] == "MIGRATION"
    assert after["TCS"]["priced_by_market_data"] is True
