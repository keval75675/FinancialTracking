"""
Market data tables (database/market_data.sql):

  investment_price_history    day end NAV / close per investment, market
                              and day
  market_data_sync_runs       one row per run of a market data job (log)
  market_data_backfill_items  items of the one-time history loads, so an
                              interrupted load resumes where it stopped

Values of the status / type columns: app/constants/market_data.py.
"""
import uuid

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func

from app.constants.market_data import (
    BackfillStatus,
    PriceMarket,
    PriceSource,
    SyncJobType,
    SyncStatus,
    SyncTrigger,
)
from app.database import Base
from app.models.investment_master import in_list


class InvestmentPriceHistory(Base):
    """
    Day end price of an investment on a market: NSE / BSE close of a
    stock, NAV of a fund. One row per investment, market and day - a
    price from a more trusted source replaces the stored one.

    No surrogate id: the primary key (investment_id, market, price_date)
    is also the index of the date range queries (charts) and keeps the
    table small (several million rows for 5 years).
    """

    __tablename__ = "investment_price_history"

    investment_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "investment_master.id",
            ondelete="CASCADE",
            name="fk_investment_price_history_investment",
        ),
        primary_key=True,
    )

    # NSE / BSE / NAV
    market = Column(String(10), primary_key=True)

    # Trading day (NAV date of a fund)
    price_date = Column(Date, primary_key=True)

    # Close / NAV
    close = Column(Numeric(18, 6), nullable=False)

    # Exchange prices only
    open = Column(Numeric(18, 6))
    high = Column(Numeric(18, 6))
    low = Column(Numeric(18, 6))
    previous_close = Column(Numeric(18, 6))
    volume = Column(BigInteger)

    # AMFI / MFAPI / NSE / BSE / YFINANCE / CAS / MANUAL / MIGRATION
    source = Column(String(10), nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        # Latest day loaded per market (daily job catch-up)
        Index("ix_investment_price_history_market_date", "market", "price_date"),
        CheckConstraint(
            in_list("market", PriceMarket.ALL),
            name="ck_investment_price_history_market",
        ),
        CheckConstraint(
            in_list("source", PriceSource.ALL),
            name="ck_investment_price_history_source",
        ),
        # Close always known; open / high / low may be 0 in a bhavcopy
        # (not traded that day)
        CheckConstraint(
            "close > 0"
            " AND (open IS NULL OR open >= 0)"
            " AND (high IS NULL OR high >= 0)"
            " AND (low IS NULL OR low >= 0)"
            " AND (previous_close IS NULL OR previous_close >= 0)"
            " AND (volume IS NULL OR volume >= 0)",
            name="ck_investment_price_history_values",
        ),
    )


class MarketDataSyncRun(Base):
    """
    One run of a market data job (scheduler, refresh button or CLI) -
    what it read and changed, warnings and error. At most one RUNNING run
    per job type (unique index) - a second refresh is refused while one
    runs.
    """

    __tablename__ = "market_data_sync_runs"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # MF_DAILY / MF_BACKFILL / STOCK_MASTER / STOCK_DAILY / STOCK_BACKFILL
    job_type = Column(String(20), nullable=False)

    # SCHEDULER / MANUAL / CLI
    trigger_type = Column(String(10), nullable=False)

    # User who pressed refresh (MANUAL) - kept empty if the user is deleted
    triggered_by = Column(
        Integer,
        ForeignKey(
            "users.id",
            ondelete="SET NULL",
            name="fk_market_data_sync_runs_user",
        ),
    )

    # RUNNING / SUCCESS / PARTIAL / FAILED
    status = Column(
        String(10),
        nullable=False,
        default=SyncStatus.RUNNING,
        server_default=SyncStatus.RUNNING,
    )

    # Day of the prices loaded (daily jobs) / range of a history load
    data_date = Column(Date)
    from_date = Column(Date)
    to_date = Column(Date)

    rows_read = Column(Integer, nullable=False, default=0, server_default="0")
    masters_created = Column(Integer, nullable=False, default=0, server_default="0")
    masters_updated = Column(Integer, nullable=False, default=0, server_default="0")
    # Duplicate masters merged into the shared one of the list
    masters_merged = Column(Integer, nullable=False, default=0, server_default="0")
    # Missing from the list for too long - set inactive
    masters_deactivated = Column(Integer, nullable=False, default=0, server_default="0")
    prices_upserted = Column(Integer, nullable=False, default=0, server_default="0")
    # Merges skipped (the user would get two holdings of the same investment)
    conflicts = Column(Integer, nullable=False, default=0, server_default="0")

    warnings = Column(JSON().with_variant(JSONB(), "postgresql"))

    error_message = Column(Text)

    started_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    completed_at = Column(DateTime(timezone=True))

    duration_ms = Column(Integer)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        # Latest runs of a job (status panel / history)
        Index("ix_market_data_sync_runs_job_started", "job_type", "started_at"),
        # One running run per job type
        Index(
            "ux_market_data_sync_runs_running",
            "job_type",
            unique=True,
            postgresql_where=text(f"status = '{SyncStatus.RUNNING}'"),
            sqlite_where=text(f"status = '{SyncStatus.RUNNING}'"),
        ),
        CheckConstraint(
            in_list("job_type", SyncJobType.ALL),
            name="ck_market_data_sync_runs_job_type",
        ),
        CheckConstraint(
            in_list("trigger_type", SyncTrigger.ALL),
            name="ck_market_data_sync_runs_trigger_type",
        ),
        CheckConstraint(
            in_list("status", SyncStatus.ALL),
            name="ck_market_data_sync_runs_status",
        ),
        # Finished <=> completed_at
        CheckConstraint(
            f"(status = '{SyncStatus.RUNNING}') = (completed_at IS NULL)",
            name="ck_market_data_sync_runs_completed",
        ),
        CheckConstraint(
            "rows_read >= 0 AND masters_created >= 0 AND masters_updated >= 0"
            " AND masters_merged >= 0 AND masters_deactivated >= 0"
            " AND prices_upserted >= 0 AND conflicts >= 0"
            " AND (duration_ms IS NULL OR duration_ms >= 0)",
            name="ck_market_data_sync_runs_counts",
        ),
        CheckConstraint(
            "from_date IS NULL OR to_date IS NULL OR from_date <= to_date",
            name="ck_market_data_sync_runs_dates",
        ),
    )


class MarketDataBackfillItem(Base):
    """
    One item of a one-time history load:
      MF_BACKFILL     item_key = AMFI scheme code
      STOCK_BACKFILL  item_key = "<market>:<trading day>", e.g. "NSE:2024-07-08"
    A load only works on the items not DONE / SKIPPED yet, so it can be
    stopped and started again.
    """

    __tablename__ = "market_data_backfill_items"

    # MF_BACKFILL / STOCK_BACKFILL
    job_type = Column(String(20), primary_key=True)

    item_key = Column(String(60), primary_key=True)

    # PENDING / DONE / FAILED / SKIPPED
    status = Column(
        String(10),
        nullable=False,
        default=BackfillStatus.PENDING,
        server_default=BackfillStatus.PENDING,
    )

    attempts = Column(Integer, nullable=False, default=0, server_default="0")

    rows_loaded = Column(Integer, nullable=False, default=0, server_default="0")

    last_error = Column(Text)

    # Run that last worked on the item
    run_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "market_data_sync_runs.id",
            ondelete="SET NULL",
            name="fk_market_data_backfill_items_run",
        ),
    )

    done_at = Column(DateTime(timezone=True))

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        # Items left to load
        Index("ix_market_data_backfill_items_status", "job_type", "status"),
        CheckConstraint(
            in_list("job_type", SyncJobType.BACKFILLS),
            name="ck_market_data_backfill_items_job_type",
        ),
        CheckConstraint(
            in_list("status", BackfillStatus.ALL),
            name="ck_market_data_backfill_items_status",
        ),
        # DONE / SKIPPED <=> done_at
        CheckConstraint(
            f"({in_list('status', BackfillStatus.FINISHED)}) = (done_at IS NOT NULL)",
            name="ck_market_data_backfill_items_done",
        ),
        CheckConstraint(
            "attempts >= 0 AND rows_loaded >= 0",
            name="ck_market_data_backfill_items_counts",
        ),
    )


# Registers the models the foreign keys above point to (users,
# investment_master) so they resolve even when only this module is
# imported.
from app.models import models  # noqa: E402,F401
from app.models import investment_master  # noqa: E402,F401
