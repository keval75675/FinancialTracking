"""
Market data models (app/models/market_data.py, the new columns of
app/models/investment_master.py) on SQLite - the rules the API tests
rely on - and the constants (app/constants/market_data.py) against the
CHECK constraints of database/market_data.sql (plain text, no database).

The script itself runs on PostgreSQL in test_market_data_db_script.py.
"""
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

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
from app.models.investment_master import InvestmentMaster
from app.models.market_data import (
    InvestmentPriceHistory,
    MarketDataBackfillItem,
    MarketDataSyncRun,
)

D = Decimal
SCRIPT = Path(__file__).resolve().parent.parent / "database" / "market_data.sql"


# -----------------------------
# Constants <-> script
# -----------------------------
def script_values(constraint: str) -> list[str]:
    """Values of the first "IN (...)" of a CHECK constraint of the script."""
    sql = SCRIPT.read_text(encoding="utf-8")
    match = re.search(rf"CONSTRAINT {constraint}\s+CHECK\s*\((.*?)\)\s*[,;\n]", sql, re.S)
    assert match, f"{constraint} not found in {SCRIPT.name}"
    values = re.search(r"IN\s*\((.*?)\)", match.group(1), re.S)
    assert values, f"{constraint} has no IN list"
    return re.findall(r"'([^']*)'", values.group(1))


@pytest.mark.parametrize(
    "constraint, values",
    [
        ("ck_investment_master_data_source", DataSource.ALL),
        ("ck_investment_master_plan_type", PlanType.ALL),
        ("ck_investment_master_option_type", OptionType.ALL),
        ("ck_investment_price_history_market", PriceMarket.ALL),
        ("ck_investment_price_history_source", PriceSource.ALL),
        ("ck_market_data_sync_runs_job_type", SyncJobType.ALL),
        ("ck_market_data_sync_runs_trigger_type", SyncTrigger.ALL),
        ("ck_market_data_sync_runs_status", SyncStatus.ALL),
        ("ck_market_data_backfill_items_job_type", SyncJobType.BACKFILLS),
        ("ck_market_data_backfill_items_status", BackfillStatus.ALL),
    ],
)
def test_script_lists_the_constants(constraint, values):
    assert script_values(constraint) == values


def test_price_sources_of_the_master_are_the_history_sources():
    sql = SCRIPT.read_text(encoding="utf-8")
    master_check = sql[sql.index("ADD CONSTRAINT ck_investment_master_price"):]
    master_check = master_check[:master_check.index(";")]
    sources = re.findall(r"'([^']*)'", master_check[master_check.index("price_source IN"):])
    assert sources == PriceSource.ALL


def test_constant_groups_are_part_of_their_lists():
    assert set(DataSource.FEEDS) < set(DataSource.ALL)
    assert set(PriceMarket.EXCHANGES) < set(PriceMarket.ALL)
    assert set(SyncJobType.BACKFILLS) < set(SyncJobType.ALL)
    assert set(SyncStatus.FINISHED) == set(SyncStatus.ALL) - {SyncStatus.RUNNING}
    assert set(BackfillStatus.FINISHED) < set(BackfillStatus.ALL)
    # Values fit their columns
    assert max(map(len, DataSource.ALL + PriceMarket.ALL + PriceSource.ALL)) <= 10
    assert max(map(len, SyncJobType.ALL)) <= 20


# -----------------------------
# Helpers
# -----------------------------
def add_master(db_session, investment_type="MF", code="122639", user_id=None, **values):
    master = InvestmentMaster(
        id=uuid.uuid4(),
        investment_type=investment_type,
        code=code,
        name=f"{investment_type} {code}",
        user_id=user_id,
        **values,
    )
    db_session.add(master)
    db_session.commit()
    return master


def assert_refused(db_session, *rows):
    db_session.add_all(rows)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


# -----------------------------
# investment_master
# -----------------------------
def test_master_defaults(db_session, seed):
    master = add_master(db_session)
    assert master.data_source == DataSource.MANUAL
    assert master.last_price is None
    assert master.plan_type is None


def test_master_with_a_price(db_session, seed):
    master = add_master(
        db_session,
        last_price=D("85.123456"),
        last_price_date=date(2025, 6, 13),
        previous_close=D("84.9"),
        price_source=PriceSource.AMFI,
    )
    db_session.refresh(master)
    assert master.last_price == D("85.123456")


@pytest.mark.parametrize(
    "values",
    [
        {"data_source": "YAHOO"},
        {"plan_type": "ADVISOR"},
        {"option_type": "DIVIDEND"},
        # price without its date / source, or date without price
        {"last_price": D("10")},
        {"last_price": D("10"), "last_price_date": date(2025, 1, 1)},
        {"last_price_date": date(2025, 1, 1), "price_source": "AMFI"},
        {"previous_close": D("10")},
        # bad values
        {"last_price": D("0"), "last_price_date": date(2025, 1, 1), "price_source": "AMFI"},
        {"last_price": D("10"), "last_price_date": date(2025, 1, 1), "price_source": "GOOGLE"},
        {"last_price": D("10"), "last_price_date": date(2025, 1, 1), "price_source": "AMFI", "previous_close": D("0")},
    ],
)
def test_master_rules(db_session, seed, values):
    assert_refused(
        db_session,
        InvestmentMaster(id=uuid.uuid4(), investment_type="MF", code="X1", name="X", **values),
    )


@pytest.mark.parametrize("column, value", [("amfi_code", "122639"), ("nse_symbol", "TCS"), ("bse_code", "532540")])
def test_one_shared_master_per_identifier(db_session, seed, column, value):
    add_master(db_session, code="A", **{column: value})
    assert_refused(
        db_session,
        InvestmentMaster(id=uuid.uuid4(), investment_type="MF", code="B", name="B", **{column: value}),
    )


@pytest.mark.parametrize("column, value", [("amfi_code", "122639"), ("nse_symbol", "TCS"), ("bse_code", "532540")])
def test_private_copies_never_clash(db_session, seed, column, value):
    add_master(db_session, code="A", **{column: value})
    add_master(db_session, code="B", user_id=1, **{column: value})
    add_master(db_session, code="C", user_id=2, **{column: value})
    assert db_session.query(InvestmentMaster).count() == 3


def test_masters_without_identifiers_never_clash(db_session, seed):
    add_master(db_session, code="A")
    add_master(db_session, code="B")
    assert db_session.query(InvestmentMaster).count() == 2


# -----------------------------
# investment_price_history
# -----------------------------
def price(master, market=PriceMarket.NAV, day=date(2025, 6, 13), close="85.5", source=PriceSource.AMFI, **values):
    return InvestmentPriceHistory(
        investment_id=master.id,
        market=market,
        price_date=day,
        close=D(close),
        source=source,
        **values,
    )


def test_one_price_per_investment_market_and_day(db_session, seed):
    master = add_master(db_session, "STOCK", "TCS")
    db_session.add_all([
        price(master, PriceMarket.NSE),
        price(master, PriceMarket.BSE),
        price(master, PriceMarket.NSE, date(2025, 6, 12)),
    ])
    db_session.commit()

    assert_refused(db_session, price(master, PriceMarket.NSE, close="90"))


def test_exchange_price_with_all_its_values(db_session, seed):
    master = add_master(db_session, "STOCK", "TCS")
    db_session.add(price(
        master, PriceMarket.NSE, source=PriceSource.NSE,
        open=D("3400"), high=D("3450.5"), low=D("0"), previous_close=D("3390"), volume=1250000,
    ))
    db_session.commit()
    stored = db_session.query(InvestmentPriceHistory).one()
    assert stored.volume == 1250000
    assert stored.created_at is not None


@pytest.mark.parametrize(
    "values",
    [
        {"market": "MCX"},
        {"source": "GOOGLE"},
        {"close": "0"},
        {"close": "-1"},
        {"open": D("-1")},
        {"high": D("-1")},
        {"low": D("-1")},
        {"previous_close": D("-1")},
        {"volume": -5},
    ],
)
def test_price_rules(db_session, seed, values):
    master = add_master(db_session)
    assert_refused(db_session, price(master, **values))


# -----------------------------
# market_data_sync_runs
# -----------------------------
def run(job_type=SyncJobType.MF_DAILY, **values):
    return MarketDataSyncRun(
        id=uuid.uuid4(),
        job_type=job_type,
        trigger_type=values.pop("trigger_type", SyncTrigger.MANUAL),
        **values,
    )


def test_run_defaults(db_session, seed):
    item = run(triggered_by=1)
    db_session.add(item)
    db_session.commit()
    db_session.refresh(item)

    assert item.status == SyncStatus.RUNNING
    assert item.started_at is not None
    assert item.completed_at is None
    assert (item.rows_read, item.masters_created, item.prices_upserted, item.conflicts) == (0, 0, 0, 0)


def test_run_warnings_are_json(db_session, seed):
    item = run(
        status=SyncStatus.PARTIAL,
        completed_at=datetime.now(timezone.utc),
        warnings=[{"type": "NAME_ONLY_MATCH", "message": "SBI Bluechip"}],
    )
    db_session.add(item)
    db_session.commit()
    db_session.expire_all()
    assert db_session.get(MarketDataSyncRun, item.id).warnings[0]["type"] == "NAME_ONLY_MATCH"


def test_one_running_run_per_job_type(db_session, seed):
    db_session.add_all([run(), run(SyncJobType.STOCK_DAILY)])
    db_session.commit()

    assert_refused(db_session, run())


def test_finished_runs_of_a_job_are_kept(db_session, seed):
    done = datetime.now(timezone.utc)
    db_session.add_all([
        run(status=SyncStatus.SUCCESS, completed_at=done),
        run(status=SyncStatus.FAILED, completed_at=done, error_message="timeout"),
        run(),
    ])
    db_session.commit()
    assert db_session.query(MarketDataSyncRun).count() == 3


@pytest.mark.parametrize(
    "values",
    [
        {"job_type": "GOLD_DAILY"},
        {"trigger_type": "CRON"},
        {"status": "DONE", "completed_at": datetime(2025, 1, 1, tzinfo=timezone.utc)},
        # finished <=> completed_at
        {"status": SyncStatus.SUCCESS},
        {"completed_at": datetime(2025, 1, 1, tzinfo=timezone.utc)},
        {"rows_read": -1},
        {"prices_upserted": -1},
        {"conflicts": -1},
        {"duration_ms": -1},
        {"from_date": date(2025, 2, 1), "to_date": date(2025, 1, 1)},
    ],
)
def test_run_rules(db_session, seed, values):
    assert_refused(db_session, run(**values))


# -----------------------------
# market_data_backfill_items
# -----------------------------
def item(job_type=SyncJobType.MF_BACKFILL, key="122639", **values):
    return MarketDataBackfillItem(job_type=job_type, item_key=key, **values)


def test_backfill_item_defaults_and_key(db_session, seed):
    db_session.add_all([
        item(),
        item(key="118989"),
        item(SyncJobType.STOCK_BACKFILL, "NSE:2024-07-08"),
        # same key, other job
        item(SyncJobType.STOCK_BACKFILL, "122639"),
    ])
    db_session.commit()
    stored = db_session.get(MarketDataBackfillItem, (SyncJobType.MF_BACKFILL, "122639"))
    assert stored.status == BackfillStatus.PENDING
    assert (stored.attempts, stored.rows_loaded) == (0, 0)

    assert_refused(db_session, item())


def test_done_item_with_its_run(db_session, seed):
    load = run(SyncJobType.MF_BACKFILL)
    db_session.add(load)
    db_session.commit()
    db_session.add(item(status=BackfillStatus.DONE, done_at=datetime.now(timezone.utc), rows_loaded=1240, attempts=1, run_id=load.id))
    db_session.commit()
    assert db_session.query(MarketDataBackfillItem).one().rows_loaded == 1240


@pytest.mark.parametrize(
    "values",
    [
        {"job_type": SyncJobType.MF_DAILY},
        {"status": "RUNNING"},
        # DONE / SKIPPED <=> done_at
        {"status": BackfillStatus.DONE},
        {"status": BackfillStatus.SKIPPED},
        {"status": BackfillStatus.FAILED, "done_at": datetime(2025, 1, 1, tzinfo=timezone.utc)},
        {"attempts": -1},
        {"rows_loaded": -1},
    ],
)
def test_backfill_item_rules(db_session, seed, values):
    job_type = values.pop("job_type", SyncJobType.MF_BACKFILL)
    assert_refused(db_session, item(job_type, **values))
