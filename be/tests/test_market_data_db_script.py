"""
Runs database/market_data.sql (and its rollback) against a real
PostgreSQL database and checks what it changes: the new investment_master
columns (with the first run filling data_source / amfi_code), the price
history, job run and history load tables, their rules, cascades and
defaults - and that the ORM models / API work on the schema it creates.

Skipped unless TEST_POSTGRES_URL is set, e.g.

    TEST_POSTGRES_URL=postgresql://postgres:postgres@localhost:5432/finance_test pytest

Every test works in its own temporary schema (dropped afterwards), so the
database may be shared - existing tables are never touched.
"""
import os
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.constants.market_data import (
    BackfillStatus,
    DataSource,
    OptionType,
    PlanType,
    PriceMarket,
    PriceSource,
    SyncJobType,
    SyncStatus,
    SyncTrigger,
)
from app.database import Base
from app.models.investment_master import InvestmentMaster
from app.models.market_data import (
    InvestmentPriceHistory,
    MarketDataBackfillItem,
    MarketDataSyncRun,
)

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL not set - PostgreSQL script tests skipped",
)

DATABASE_DIR = Path(__file__).resolve().parent.parent / "database"
SCRIPT = DATABASE_DIR / "market_data.sql"
ROLLBACK = DATABASE_DIR / "market_data_rollback.sql"

NEW_TABLES = (
    "investment_price_history",
    "market_data_sync_runs",
    "market_data_backfill_items",
)
NEW_MASTER_COLUMNS = (
    "amfi_code",
    "isin_reinvest",
    "scheme_type",
    "plan_type",
    "option_type",
    "nse_symbol",
    "nse_series",
    "bse_code",
    "bse_group",
    "data_source",
    "last_price",
    "last_price_date",
    "previous_close",
    "price_source",
    "last_synced_at",
    "missing_since",
    "history_from",
)
NEW_MASTER_INDEXES = (
    "ix_investment_master_isin",
    "ix_investment_master_type_name",
    "ux_investment_master_amfi_code",
    "ux_investment_master_nse_symbol",
    "ux_investment_master_bse_code",
)
NEW_MASTER_CONSTRAINTS = (
    "ck_investment_master_data_source",
    "ck_investment_master_plan_type",
    "ck_investment_master_option_type",
    "ck_investment_master_price",
)
MODELS = (InvestmentPriceHistory, MarketDataSyncRun, MarketDataBackfillItem)

# The database as it is BEFORE this feature (the ORM models already have
# the new objects - they are taken out again)
BEFORE_FEATURE = (
    "DROP TABLE market_data_backfill_items;"
    " DROP TABLE market_data_sync_runs;"
    " DROP TABLE investment_price_history;"
    + "".join(f" DROP INDEX {name};" for name in NEW_MASTER_INDEXES)
    + "".join(f" ALTER TABLE investment_master DROP CONSTRAINT {name};" for name in NEW_MASTER_CONSTRAINTS)
    + "".join(f" ALTER TABLE investment_master DROP COLUMN {name};" for name in NEW_MASTER_COLUMNS)
)


# -----------------------------
# Running SQL
# -----------------------------
def run_sql(engine, sql):
    """
    Runs SQL as psql would (autocommit - a script manages its own
    transaction). Returns the NOTICE messages.
    """
    connection = engine.raw_connection()
    try:
        connection.driver_connection.autocommit = True
        with connection.cursor() as cursor:
            try:
                cursor.execute(sql)
            except Exception:
                # the script's BEGIN is still open (aborted) - in autocommit
                # the pool's reset does not end it
                cursor.execute("ROLLBACK")
                raise
        return list(connection.driver_connection.notices)
    finally:
        connection.driver_connection.autocommit = False
        connection.close()


def run_sql_file(engine, path):
    return run_sql(engine, path.read_text(encoding="utf-8"))


@contextmanager
def temp_schema(before_sql=""):
    """
    Temporary schema with the tables of the application as they are
    before this feature (+ `before_sql`). The script is NOT run.
    """
    schema = f"market_data_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    engine = create_engine(
        POSTGRES_URL,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    try:
        Base.metadata.create_all(engine)
        run_sql(engine, BEFORE_FEATURE + before_sql)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture()
def engine():
    """Overrides the SQLite engine of conftest: PostgreSQL + the script."""
    with temp_schema() as engine:
        run_sql_file(engine, SCRIPT)
        yield engine


@pytest.fixture()
def seed(seed, db_session):
    """
    conftest seed, with its session released: it is left idle in a
    transaction, whose locks would make the rollback script wait.
    """
    db_session.close()
    return seed


# -----------------------------
# Helpers (plain SQL)
# -----------------------------
def scalar(engine, sql, **params):
    with engine.connect() as connection:
        return connection.execute(text(sql), params).scalar()


def rows(engine, sql, **params):
    with engine.connect() as connection:
        return connection.execute(text(sql), params).mappings().all()


def execute(engine, sql, **params):
    with engine.begin() as connection:
        connection.execute(text(sql), params)


def table_exists(engine, name):
    return scalar(engine, "SELECT to_regclass(:name) IS NOT NULL", name=name)


def column_exists(engine, table, column):
    return bool(scalar(
        engine,
        """
        SELECT COUNT(*) FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = :table AND column_name = :column
        """,
        table=table,
        column=column,
    ))


def index_names(engine):
    with engine.connect() as connection:
        return set(
            connection.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")
            ).scalars()
        )


def constraint_names(engine, table):
    with engine.connect() as connection:
        return set(
            connection.execute(
                text(
                    """
                    SELECT c.conname FROM pg_constraint c
                      JOIN pg_class t ON t.oid = c.conrelid
                      JOIN pg_namespace n ON n.oid = t.relnamespace
                     WHERE n.nspname = current_schema() AND t.relname = :table
                    """
                ),
                {"table": table},
            ).scalars()
        )


def add_user(engine, user_id=1):
    execute(
        engine,
        "INSERT INTO users (id, email, password_hash) VALUES (:id, :email, 'x')",
        id=user_id,
        email=f"user{user_id}@test.com",
    )


def add_master(engine, investment_type="MF", code="122639", user_id=None, **values):
    """investment_master row (plain SQL) - returns its id."""
    row = {
        "id": str(uuid.uuid4()),
        "investment_type": investment_type,
        "code": code,
        "name": values.pop("name", f"{investment_type} {code}"),
        "user_id": user_id,
        **values,
    }
    columns = ", ".join(row)
    params = ", ".join(f":{key}" for key in row)
    execute(engine, f"INSERT INTO investment_master ({columns}) VALUES ({params})", **row)
    return row["id"]


def add_price(engine, master_id, market="NAV", day=date(2025, 6, 13), close=Decimal("85.5"), source="AMFI", **values):
    row = {
        "investment_id": master_id,
        "market": market,
        "price_date": day,
        "close": close,
        "source": source,
        **values,
    }
    columns = ", ".join(row)
    params = ", ".join(f":{key}" for key in row)
    execute(engine, f"INSERT INTO investment_price_history ({columns}) VALUES ({params})", **row)


def add_run(engine, job_type="MF_DAILY", **values):
    row = {"job_type": job_type, "trigger_type": values.pop("trigger_type", "MANUAL"), **values}
    columns = ", ".join(row)
    params = ", ".join(f":{key}" for key in row)
    with engine.begin() as connection:
        return connection.execute(
            text(f"INSERT INTO market_data_sync_runs ({columns}) VALUES ({params}) RETURNING id"),
            row,
        ).scalar()


def add_item(engine, job_type="MF_BACKFILL", key="122639", **values):
    row = {"job_type": job_type, "item_key": key, **values}
    columns = ", ".join(row)
    params = ", ".join(f":{key}" for key in row)
    execute(engine, f"INSERT INTO market_data_backfill_items ({columns}) VALUES ({params})", **row)


def add_holding(engine, master_id, user_id=1, account_type="MF"):
    account_id = str(uuid.uuid4())
    holding_id = str(uuid.uuid4())
    execute(
        engine,
        "INSERT INTO investment_accounts (id, name, account_type, user_id) VALUES (:id, :name, :type, :user_id)",
        id=account_id,
        name=f"Account {account_id[:6]}",
        type=account_type,
        user_id=user_id,
    )
    execute(
        engine,
        """
        INSERT INTO investment_holdings
            (id, investment_account_id, investment_id, holding_type, units,
             average_price, current_price, invested_amount, current_value,
             profit_loss, profit_percentage, last_updated, user_id)
        VALUES
            (:id, :account_id, :master_id, 'CURRENT', 100.5, 50, 60, 5025,
             6030, 1005, 20, '2025-06-01 10:00:00', :user_id)
        """,
        id=holding_id,
        account_id=account_id,
        master_id=master_id,
        user_id=user_id,
    )
    return holding_id


def refused(engine, constraint, function, *args, **kwargs):
    with pytest.raises(IntegrityError, match=constraint):
        function(engine, *args, **kwargs)


# -----------------------------
# Starting point / prerequisites
# -----------------------------
def test_database_before_the_script_has_no_market_data():
    """The starting point of the other tests really is the old schema."""
    with temp_schema() as engine:
        for table in NEW_TABLES:
            assert not table_exists(engine, table)
        for column in NEW_MASTER_COLUMNS:
            assert not column_exists(engine, "investment_master", column)
        assert not set(NEW_MASTER_INDEXES) & index_names(engine)


def test_script_refuses_a_database_without_the_tables():
    schema = f"market_data_empty_{uuid.uuid4().hex[:12]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(POSTGRES_URL, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with pytest.raises(Exception, match="missing table"):
            run_sql_file(engine, SCRIPT)
        # nothing was created (one transaction)
        assert not table_exists(engine, "investment_price_history")
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


# -----------------------------
# Schema vs ORM models
# -----------------------------
def test_script_creates_the_tables_columns_and_indexes(engine):
    for table in NEW_TABLES:
        assert table_exists(engine, table)
    for column in NEW_MASTER_COLUMNS:
        assert column_exists(engine, "investment_master", column)
    assert set(NEW_MASTER_INDEXES) <= index_names(engine)


def column_map(engine, table):
    return {
        column["name"]: (column["type"].compile(dialect=postgresql.dialect()), column["nullable"])
        for column in inspect(engine).get_columns(table)
    }


def model_column_map(model_table):
    return {
        column.name: (column.type.compile(dialect=postgresql.dialect()), column.nullable)
        for column in model_table.columns
    }


@pytest.mark.parametrize("table", NEW_TABLES + ("investment_master",))
def test_columns_match_the_orm_model(engine, table):
    """Names, types and nullability."""
    assert column_map(engine, table) == model_column_map(Base.metadata.tables[table])


def test_primary_keys_match_the_orm_model(engine):
    inspector = inspect(engine)
    for model in MODELS:
        db_key = inspector.get_pk_constraint(model.__tablename__)["constrained_columns"]
        assert db_key == [column.name for column in model.__table__.primary_key.columns]


def test_indexes_match_the_orm_model(engine):
    model_indexes = {index.name for model in MODELS for index in model.__table__.indexes}
    model_indexes |= {
        index.name
        for index in InvestmentMaster.__table__.indexes
        if index.name in NEW_MASTER_INDEXES
    }
    assert model_indexes == {
        "ix_investment_price_history_market_date",
        "ix_market_data_sync_runs_job_started",
        "ux_market_data_sync_runs_running",
        "ix_market_data_backfill_items_status",
        *NEW_MASTER_INDEXES,
    }
    assert model_indexes <= index_names(engine)


@pytest.mark.parametrize("model", MODELS + (InvestmentMaster,))
def test_check_constraints_match_the_orm_model(engine, model):
    db_checks = {name for name in constraint_names(engine, model.__tablename__) if name.startswith("ck_")}
    model_checks = {
        constraint.name
        for constraint in model.__table__.constraints
        if constraint.name and constraint.name.startswith("ck_")
    }
    assert db_checks == model_checks


def test_comments_are_added(engine):
    comment = scalar(
        engine,
        "SELECT col_description('investment_master'::regclass, "
        "(SELECT attnum FROM pg_attribute WHERE attrelid = 'investment_master'::regclass "
        "AND attname = 'exchange'))",
    )
    assert comment.startswith("STOCK: exchange the price is taken from")
    assert scalar(engine, "SELECT obj_description('investment_price_history'::regclass)").startswith("Day end price")


# -----------------------------
# First run - existing masters
# -----------------------------
def test_first_run_fills_data_source_and_amfi_code():
    with temp_schema() as engine:
        add_user(engine)
        cas_fund = add_master(engine, "MF", "122639")
        rta_fund = add_master(engine, "MF", "P8042", name="RTA coded fund")
        padded_fund = add_master(engine, "MF", " 118989 ", name="Padded code")
        cas_stock = add_master(engine, "STOCK", "500325", name="Reliance")
        private_fund = add_master(engine, "MF", "120503", user_id=1, name="My fund")
        gold = add_master(engine, "GOLD", "GOLD24K", user_id=1, name="Gold")
        shared_gold = add_master(engine, "GOLD", "GOLD22K", name="Old shared gold")

        run_sql_file(engine, SCRIPT)

        stored = {
            str(row["id"]): row
            for row in rows(engine, "SELECT id, data_source, amfi_code FROM investment_master")
        }
        # shared funds / stocks came from the CAS import
        assert stored[cas_fund]["data_source"] == "CAS"
        assert stored[cas_stock]["data_source"] == "CAS"
        assert stored[rta_fund]["data_source"] == "CAS"
        # private rows and other types were entered by hand
        assert stored[private_fund]["data_source"] == "MANUAL"
        assert stored[gold]["data_source"] == "MANUAL"
        assert stored[shared_gold]["data_source"] == "MANUAL"

        # AMFI codes: funds with a 5 / 6 digit code only
        assert stored[cas_fund]["amfi_code"] == "122639"
        assert stored[padded_fund]["amfi_code"] == "118989"
        assert stored[private_fund]["amfi_code"] == "120503"
        assert stored[rta_fund]["amfi_code"] is None
        assert stored[cas_stock]["amfi_code"] is None
        assert stored[gold]["amfi_code"] is None


def test_first_run_leaves_a_shared_duplicate_code_empty():
    """Two shared funds with one code would break the unique index - the sync merges them."""
    with temp_schema() as engine:
        add_user(engine)
        first = add_master(engine, "MF", "122639", name="PPFAS copy 1")
        second = add_master(engine, "MF", "122639", name="PPFAS copy 2")
        private = add_master(engine, "MF", "122639", user_id=1, name="PPFAS private")

        run_sql_file(engine, SCRIPT)

        stored = {str(row["id"]): row["amfi_code"] for row in rows(engine, "SELECT id, amfi_code FROM investment_master")}
        assert stored[first] is None
        assert stored[second] is None
        assert stored[private] == "122639"


def test_duplicate_isins_are_reported():
    with temp_schema() as engine:
        add_master(engine, "MF", "122639", isin="INF879O01027", name="Copy 1")
        add_master(engine, "MF", "P8042", isin="inf879o01027", name="Copy 2")
        add_master(engine, "STOCK", "TCS", isin="INE467B01029")

        notices = run_sql_file(engine, SCRIPT)

        assert any("1 ISIN(s) used by more than one shared fund / stock" in notice for notice in notices)


def test_no_report_without_duplicates():
    with temp_schema() as engine:
        add_master(engine, "MF", "122639", isin="INF879O01027")
        notices = run_sql_file(engine, SCRIPT)
        assert not any("ISIN(s) used by more than one" in notice for notice in notices)


def test_holdings_keep_their_prices():
    """The script only adds - MF / STOCK holdings are not touched yet."""
    with temp_schema() as engine:
        add_user(engine)
        fund = add_master(engine, "MF", "122639")
        add_holding(engine, fund)
        before = rows(engine, "SELECT * FROM investment_holdings")

        run_sql_file(engine, SCRIPT)

        assert rows(engine, "SELECT * FROM investment_holdings") == before
        # and no price is made up for the master
        assert scalar(engine, "SELECT last_price FROM investment_master") is None


def test_script_can_run_again(engine):
    """Data of the first run (and what the jobs changed since) is kept."""
    add_user(engine)
    fund = add_master(engine, "MF", "119551", data_source="CAS")
    execute(
        engine,
        """
        UPDATE investment_master
           SET data_source = 'AMFI', amfi_code = NULL, last_price = 85.5,
               last_price_date = '2025-06-13', price_source = 'AMFI'
         WHERE id = :id
        """,
        id=fund,
    )
    add_price(engine, fund)
    add_run(engine, status="SUCCESS", completed_at=datetime(2025, 6, 13, tzinfo=timezone.utc))
    add_item(engine)

    run_sql_file(engine, SCRIPT)

    master = rows(engine, "SELECT data_source, amfi_code, last_price FROM investment_master")[0]
    assert master["data_source"] == "AMFI"
    assert master["amfi_code"] is None
    assert master["last_price"] == Decimal("85.5")
    assert scalar(engine, "SELECT COUNT(*) FROM investment_price_history") == 1
    assert scalar(engine, "SELECT COUNT(*) FROM market_data_sync_runs") == 1
    assert scalar(engine, "SELECT COUNT(*) FROM market_data_backfill_items") == 1
    assert set(NEW_MASTER_CONSTRAINTS) <= constraint_names(engine, "investment_master")


# -----------------------------
# investment_master rules
# -----------------------------
@pytest.mark.parametrize("value", DataSource.ALL)
def test_every_data_source_is_accepted(engine, value):
    add_master(engine, data_source=value)


@pytest.mark.parametrize("plan_type, option_type", [(p, o) for p in PlanType.ALL for o in OptionType.ALL])
def test_every_plan_and_option_is_accepted(engine, plan_type, option_type):
    add_master(engine, plan_type=plan_type, option_type=option_type)


@pytest.mark.parametrize("source", PriceSource.ALL)
def test_master_price_from_every_source(engine, source):
    add_master(engine, last_price=Decimal("85.123456"), last_price_date=date(2025, 6, 13), price_source=source)


@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"data_source": "YAHOO"}, "ck_investment_master_data_source"),
        ({"plan_type": "ADVISOR"}, "ck_investment_master_plan_type"),
        ({"option_type": "DIVIDEND"}, "ck_investment_master_option_type"),
        ({"last_price": Decimal("10")}, "ck_investment_master_price"),
        # a NULL price source / price must not slip through (NULL IN (...) is unknown)
        ({"last_price": Decimal("10"), "last_price_date": date(2025, 1, 1)}, "ck_investment_master_price"),
        ({"last_price_date": date(2025, 1, 1), "price_source": "AMFI"}, "ck_investment_master_price"),
        ({"previous_close": Decimal("10")}, "ck_investment_master_price"),
        ({"last_price": Decimal("0"), "last_price_date": date(2025, 1, 1), "price_source": "AMFI"}, "ck_investment_master_price"),
        ({"last_price": Decimal("10"), "last_price_date": date(2025, 1, 1), "price_source": "GOOGLE"}, "ck_investment_master_price"),
        (
            {"last_price": Decimal("10"), "last_price_date": date(2025, 1, 1), "price_source": "AMFI", "previous_close": Decimal("0")},
            "ck_investment_master_price",
        ),
    ],
)
def test_master_rules(engine, values, constraint):
    refused(engine, constraint, add_master, **values)


@pytest.mark.parametrize(
    "column, value, index",
    [
        ("amfi_code", "122639", "ux_investment_master_amfi_code"),
        ("nse_symbol", "TCS", "ux_investment_master_nse_symbol"),
        ("bse_code", "532540", "ux_investment_master_bse_code"),
    ],
)
def test_one_shared_master_per_identifier(engine, column, value, index):
    add_user(engine)
    add_master(engine, code="A", **{column: value})
    # private copies never clash
    add_master(engine, code="B", user_id=1, **{column: value})
    refused(engine, index, add_master, code="C", **{column: value})


def test_data_source_defaults_to_manual(engine):
    master = add_master(engine, "GOLD", "GOLD24K")
    assert scalar(engine, "SELECT data_source FROM investment_master WHERE id = :id", id=master) == "MANUAL"


# -----------------------------
# investment_price_history rules
# -----------------------------
@pytest.mark.parametrize("market", PriceMarket.ALL)
@pytest.mark.parametrize("source", PriceSource.ALL)
def test_every_market_and_source_is_accepted(engine, market, source):
    add_price(engine, add_master(engine), market=market, source=source)


def test_one_price_per_investment_market_and_day(engine):
    master = add_master(engine, "STOCK", "TCS")
    add_price(engine, master, "NSE")
    add_price(engine, master, "BSE")
    add_price(engine, master, "NSE", date(2025, 6, 12))

    refused(engine, "investment_price_history_pkey", add_price, master, "NSE", close=Decimal("90"))


@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"market": "MCX"}, "ck_investment_price_history_market"),
        ({"source": "GOOGLE"}, "ck_investment_price_history_source"),
        ({"close": Decimal("0")}, "ck_investment_price_history_values"),
        ({"open": Decimal("-1")}, "ck_investment_price_history_values"),
        ({"high": Decimal("-1")}, "ck_investment_price_history_values"),
        ({"low": Decimal("-1")}, "ck_investment_price_history_values"),
        ({"previous_close": Decimal("-1")}, "ck_investment_price_history_values"),
        ({"volume": -1}, "ck_investment_price_history_values"),
    ],
)
def test_price_rules(engine, values, constraint):
    refused(engine, constraint, add_price, add_master(engine), **values)


def test_price_of_a_day_without_trades(engine):
    """A bhavcopy row may have 0 open / high / low and no volume."""
    add_price(
        engine, add_master(engine, "STOCK", "SMEX"), "NSE", source="NSE",
        open=Decimal("0"), high=Decimal("0"), low=Decimal("0"), previous_close=Decimal("12.5"), volume=0,
    )


def test_price_of_an_unknown_investment_is_refused(engine):
    refused(engine, "fk_investment_price_history_investment", add_price, str(uuid.uuid4()))


def test_deleting_a_master_deletes_its_prices_only(engine):
    kept = add_master(engine, code="KEEP")
    deleted = add_master(engine, code="DELETE")
    for day in (12, 13):
        add_price(engine, kept, day=date(2025, 6, day))
        add_price(engine, deleted, day=date(2025, 6, day))

    execute(engine, "DELETE FROM investment_master WHERE id = :id", id=deleted)

    assert scalar(engine, "SELECT COUNT(*) FROM investment_price_history") == 2
    assert str(scalar(engine, "SELECT DISTINCT investment_id FROM investment_price_history")) == kept


def test_prices_default_their_timestamps(engine):
    add_price(engine, add_master(engine))
    row = rows(engine, "SELECT created_at, updated_at FROM investment_price_history")[0]
    assert row["created_at"] is not None
    assert row["updated_at"] is not None


# -----------------------------
# market_data_sync_runs rules
# -----------------------------
def test_run_defaults(engine):
    run_id = add_run(engine)
    row = rows(engine, "SELECT * FROM market_data_sync_runs WHERE id = :id", id=run_id)[0]
    assert isinstance(row["id"], uuid.UUID)
    assert row["status"] == "RUNNING"
    assert row["started_at"] is not None
    assert row["completed_at"] is None
    assert (row["rows_read"], row["masters_created"], row["masters_updated"], row["masters_merged"]) == (0, 0, 0, 0)
    assert (row["masters_deactivated"], row["prices_upserted"], row["conflicts"]) == (0, 0, 0)


@pytest.mark.parametrize("job_type", SyncJobType.ALL)
@pytest.mark.parametrize("trigger_type", SyncTrigger.ALL)
def test_every_job_and_trigger_is_accepted(engine, job_type, trigger_type):
    add_run(engine, job_type, trigger_type=trigger_type)


@pytest.mark.parametrize("status", SyncStatus.FINISHED)
def test_every_finished_status_is_accepted(engine, status):
    add_run(engine, status=status, completed_at=datetime(2025, 6, 13, tzinfo=timezone.utc), duration_ms=1500)


def test_one_running_run_per_job_type(engine):
    add_run(engine, "MF_DAILY")
    add_run(engine, "STOCK_DAILY")
    add_run(engine, "MF_DAILY", status="SUCCESS", completed_at=datetime(2025, 6, 13, tzinfo=timezone.utc))

    refused(engine, "ux_market_data_sync_runs_running", add_run, "MF_DAILY")


def test_finished_run_frees_the_job(engine):
    run_id = add_run(engine, "MF_DAILY")
    execute(
        engine,
        "UPDATE market_data_sync_runs SET status = 'FAILED', completed_at = now(), error_message = 'timeout' WHERE id = :id",
        id=run_id,
    )
    add_run(engine, "MF_DAILY")


@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"job_type": "GOLD_DAILY"}, "ck_market_data_sync_runs_job_type"),
        ({"trigger_type": "CRON"}, "ck_market_data_sync_runs_trigger_type"),
        ({"status": "DONE", "completed_at": datetime(2025, 1, 1, tzinfo=timezone.utc)}, "ck_market_data_sync_runs_status"),
        ({"status": "SUCCESS"}, "ck_market_data_sync_runs_completed"),
        ({"completed_at": datetime(2025, 1, 1, tzinfo=timezone.utc)}, "ck_market_data_sync_runs_completed"),
        ({"rows_read": -1}, "ck_market_data_sync_runs_counts"),
        ({"masters_merged": -1}, "ck_market_data_sync_runs_counts"),
        ({"prices_upserted": -1}, "ck_market_data_sync_runs_counts"),
        ({"duration_ms": -1}, "ck_market_data_sync_runs_counts"),
        ({"from_date": date(2025, 2, 1), "to_date": date(2025, 1, 1)}, "ck_market_data_sync_runs_dates"),
    ],
)
def test_run_rules(engine, values, constraint):
    job_type = values.pop("job_type", "MF_DAILY")
    refused(engine, constraint, add_run, job_type, **values)


def test_deleting_the_user_keeps_the_run(engine):
    add_user(engine, 5)
    run_id = add_run(engine, triggered_by=5)
    execute(engine, "DELETE FROM users WHERE id = 5")
    assert scalar(engine, "SELECT triggered_by FROM market_data_sync_runs WHERE id = :id", id=run_id) is None


def test_run_of_an_unknown_user_is_refused(engine):
    refused(engine, "fk_market_data_sync_runs_user", add_run, triggered_by=404)


def test_run_warnings_are_jsonb(engine):
    run_id = add_run(
        engine,
        status="PARTIAL",
        completed_at=datetime(2025, 6, 13, tzinfo=timezone.utc),
        warnings='[{"type": "NAME_ONLY_MATCH", "message": "SBI Bluechip"}]',
    )
    assert scalar(
        engine,
        "SELECT warnings -> 0 ->> 'type' FROM market_data_sync_runs WHERE id = :id",
        id=run_id,
    ) == "NAME_ONLY_MATCH"


# -----------------------------
# market_data_backfill_items rules
# -----------------------------
@pytest.mark.parametrize("job_type", SyncJobType.BACKFILLS)
@pytest.mark.parametrize("status", BackfillStatus.ALL)
def test_every_backfill_job_and_status_is_accepted(engine, job_type, status):
    done_at = datetime(2025, 6, 13, tzinfo=timezone.utc) if status in BackfillStatus.FINISHED else None
    add_item(engine, job_type, status=status, done_at=done_at)


def test_backfill_item_defaults_and_key(engine):
    add_item(engine, "MF_BACKFILL", "122639")
    add_item(engine, "STOCK_BACKFILL", "122639")
    add_item(engine, "STOCK_BACKFILL", "NSE:2024-07-08")
    row = rows(engine, "SELECT * FROM market_data_backfill_items WHERE item_key = 'NSE:2024-07-08'")[0]
    assert (row["status"], row["attempts"], row["rows_loaded"]) == ("PENDING", 0, 0)

    refused(engine, "market_data_backfill_items_pkey", add_item, "MF_BACKFILL", "122639")


@pytest.mark.parametrize(
    "values, constraint",
    [
        ({"job_type": "MF_DAILY"}, "ck_market_data_backfill_items_job_type"),
        ({"status": "RUNNING"}, "ck_market_data_backfill_items_status"),
        ({"status": "DONE"}, "ck_market_data_backfill_items_done"),
        ({"status": "SKIPPED"}, "ck_market_data_backfill_items_done"),
        ({"status": "FAILED", "done_at": datetime(2025, 1, 1, tzinfo=timezone.utc)}, "ck_market_data_backfill_items_done"),
        ({"attempts": -1}, "ck_market_data_backfill_items_counts"),
        ({"rows_loaded": -1}, "ck_market_data_backfill_items_counts"),
    ],
)
def test_backfill_item_rules(engine, values, constraint):
    job_type = values.pop("job_type", "MF_BACKFILL")
    refused(engine, constraint, add_item, job_type, **values)


def test_deleting_the_run_keeps_the_item(engine):
    run_id = add_run(engine, "MF_BACKFILL")
    add_item(engine, run_id=run_id)
    execute(engine, "DELETE FROM market_data_sync_runs WHERE id = :id", id=run_id)
    assert scalar(engine, "SELECT run_id FROM market_data_backfill_items") is None


# -----------------------------
# Rollback
# -----------------------------
def test_rollback_removes_the_changes_and_keeps_the_masters(engine):
    add_user(engine)
    fund = add_master(engine, "MF", "119551", last_price=Decimal("85.5"), last_price_date=date(2025, 6, 13), price_source="AMFI")
    holding = add_holding(engine, fund)
    add_price(engine, fund)
    add_item(engine, run_id=add_run(engine, "MF_BACKFILL"))

    run_sql_file(engine, ROLLBACK)

    for table in NEW_TABLES:
        assert not table_exists(engine, table)
    for column in NEW_MASTER_COLUMNS:
        assert not column_exists(engine, "investment_master", column)
    assert not set(NEW_MASTER_INDEXES) & index_names(engine)
    assert not set(NEW_MASTER_CONSTRAINTS) & constraint_names(engine, "investment_master")
    # masters / holdings stay
    assert str(scalar(engine, "SELECT id FROM investment_master")) == fund
    assert str(scalar(engine, "SELECT id FROM investment_holdings")) == holding
    # as before the feature: no comment on exchange
    assert scalar(
        engine,
        "SELECT col_description('investment_master'::regclass, "
        "(SELECT attnum FROM pg_attribute WHERE attrelid = 'investment_master'::regclass "
        "AND attname = 'exchange'))",
    ) is None


def test_rollback_can_run_again_and_script_reapplies(engine):
    run_sql_file(engine, ROLLBACK)
    run_sql_file(engine, ROLLBACK)

    run_sql_file(engine, SCRIPT)

    for table in NEW_TABLES:
        assert table_exists(engine, table)
    assert set(NEW_MASTER_INDEXES) <= index_names(engine)
    for table in NEW_TABLES + ("investment_master",):
        assert column_map(engine, table) == model_column_map(Base.metadata.tables[table])


# -----------------------------
# ORM / API on the script schema
# -----------------------------
def test_orm_models_work_with_the_script_schema(engine, seed):
    Session = sessionmaker(bind=engine)
    with Session() as db:
        master = InvestmentMaster(
            id=uuid.uuid4(),
            investment_type="STOCK",
            code="TCS",
            name="Tata Consultancy Services",
            isin="INE467B01029",
            exchange="NSE",
            nse_symbol="TCS",
            nse_series="EQ",
            bse_code="532540",
            bse_group="A",
            data_source=DataSource.NSE,
            last_price=Decimal("3450.55"),
            last_price_date=date(2025, 6, 13),
            previous_close=Decimal("3420.1"),
            price_source=PriceSource.NSE,
        )
        db.add(master)
        db.flush()
        db.add_all([
            InvestmentPriceHistory(
                investment_id=master.id, market=PriceMarket.NSE, price_date=date(2025, 6, 13),
                close=Decimal("3450.55"), open=Decimal("3425"), high=Decimal("3460"), low=Decimal("3410"),
                previous_close=Decimal("3420.1"), volume=1250000, source=PriceSource.NSE,
            ),
            InvestmentPriceHistory(
                investment_id=master.id, market=PriceMarket.BSE, price_date=date(2025, 6, 13),
                close=Decimal("3451"), source=PriceSource.BSE,
            ),
        ])
        run = MarketDataSyncRun(
            job_type=SyncJobType.STOCK_DAILY,
            trigger_type=SyncTrigger.MANUAL,
            triggered_by=1,
            data_date=date(2025, 6, 13),
            warnings=[{"type": "MISSING_FILE", "message": "BSE bhavcopy not published yet"}],
        )
        db.add(run)
        db.flush()
        db.add(MarketDataBackfillItem(job_type=SyncJobType.STOCK_BACKFILL, item_key="NSE:2025-06-13", run_id=run.id))
        db.commit()
        master_id = master.id

    with Session() as db:
        stored = db.get(InvestmentMaster, master_id)
        assert stored.last_price == Decimal("3450.550000")
        assert stored.data_source == "NSE"
        assert db.query(InvestmentPriceHistory).filter_by(investment_id=master_id).count() == 2
        stored_run = db.query(MarketDataSyncRun).one()
        assert stored_run.status == SyncStatus.RUNNING
        assert stored_run.warnings[0]["type"] == "MISSING_FILE"
        assert db.query(MarketDataBackfillItem).one().status == BackfillStatus.PENDING

        # finishing the run
        stored_run.status = SyncStatus.SUCCESS
        stored_run.completed_at = datetime.now(timezone.utc)
        db.commit()


def test_api_refuses_deleting_a_held_master_and_deletes_prices(client, seed, engine):
    fund = add_master(engine, "MF", "119551", name="Parag Parikh Flexi Cap", amc_name="PPFAS")
    held = add_master(engine, "MF", "118989", name="HDFC Mid Cap", amc_name="HDFC")
    add_holding(engine, held)
    for master in (fund, held):
        add_price(engine, master)

    response = client.delete(f"/investments/{held}")
    assert response.status_code == 400
    assert "1 holding(s)" in response.json()["detail"]

    assert client.delete(f"/investments/{fund}").status_code == 200
    assert scalar(engine, "SELECT COUNT(*) FROM investment_price_history") == 1
    assert str(scalar(engine, "SELECT investment_id FROM investment_price_history")) == held


def test_api_lists_the_market_data_fields(client, seed, engine):
    add_master(
        engine, "MF", "122639", name="PPFAS Flexi Cap - Direct Growth", amc_name="PPFAS",
        is_active=True, amfi_code="122639", plan_type="DIRECT", option_type="GROWTH", data_source="AMFI",
        last_price=Decimal("85.1234"), last_price_date=date(2025, 6, 13), price_source="AMFI",
    )
    body = client.get("/investments").json()
    assert len(body) == 1
    assert body[0]["data_source"] == "AMFI"
    assert body[0]["plan_type"] == "DIRECT"
    assert Decimal(str(body[0]["last_price"])) == Decimal("85.1234")
