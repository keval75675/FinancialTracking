from datetime import date

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.constants.investment_type import InvestmentType
from app.constants.market_data import (
    BACKFILL_MAX_ATTEMPTS,
    DEFAULT_HISTORY_YEARS,
    BackfillStatus,
    PriceMarket,
    PriceSource,
    SyncJobType,
    SyncWarning,
)
from app.market_data.feeds import MarketDataFeeds
from app.market_data.mfapi_parser import parse_scheme
from app.models.investment_holding import InvestmentHolding
from app.models.investment_master import InvestmentMaster
from app.models.market_data import MarketDataBackfillItem, MarketDataSyncRun
from app.services.market_data_run_service import JobResult, MarketDataRunService, utc_now
from app.services.master_sync_service import MasterSyncService
from app.services.price_history_service import PriceHistoryService
from app.services.stock_sync_service import StockSyncService
from app.utils.market_calendar import previous_weekday, today_ist, weekdays_between

# item_key of a bhavcopy: "NSE:2024-07-08"
ITEM_KEY_SEPARATOR = ":"


def history_start(today: date, years: int) -> date:
    return today - relativedelta(years=years)


def stock_item_key(market: str, day: date) -> str:
    return f"{market}{ITEM_KEY_SEPARATOR}{day.isoformat()}"


def parse_stock_item_key(key: str) -> tuple[str, date]:
    market, day = key.split(ITEM_KEY_SEPARATOR, 1)
    return market, date.fromisoformat(day)


class MarketDataBackfillService:
    """
    One-time history loads - run by hand (refresh panel / CLI) once the
    database is ready for millions of prices:

      MF_BACKFILL     NAV history of every fund with an AMFI code
                      (api.mfapi.in), funds held by a user first
      STOCK_BACKFILL  NSE / BSE bhavcopy of every weekday (newest first) -
                      prices of the stocks already in the master list (no
                      delisted stock is added)

    Each scheme / bhavcopy is an item of market_data_backfill_items: a
    load only works on the items not done yet, so it can be stopped and
    started again. Failed items are tried again by the next load (at most
    BACKFILL_MAX_ATTEMPTS times). Every item is saved on its own.
    """

    # -----------------------------
    # Items
    # -----------------------------
    @staticmethod
    def add_items(db: Session, job_type: str, keys) -> int:
        """New items (PENDING) - existing ones are kept as they are."""
        keys = list(dict.fromkeys(keys))
        existing = {
            key
            for (key,) in db.query(MarketDataBackfillItem.item_key)
            .filter(MarketDataBackfillItem.job_type == job_type)
            .all()
        }
        new = [key for key in keys if key not in existing]
        db.add_all(
            MarketDataBackfillItem(job_type=job_type, item_key=key, status=BackfillStatus.PENDING)
            for key in new
        )
        db.commit()
        return len(new)

    @staticmethod
    def items_to_load(db: Session, job_type: str) -> list[MarketDataBackfillItem]:
        return (
            db.query(MarketDataBackfillItem)
            .filter(
                MarketDataBackfillItem.job_type == job_type,
                (
                    (MarketDataBackfillItem.status == BackfillStatus.PENDING)
                    | (
                        (MarketDataBackfillItem.status == BackfillStatus.FAILED)
                        & (MarketDataBackfillItem.attempts < BACKFILL_MAX_ATTEMPTS)
                    )
                ),
            )
            .all()
        )

    @staticmethod
    def finish_item(item: MarketDataBackfillItem, status: str, run: MarketDataSyncRun | None, rows: int = 0, error: str | None = None):
        item.attempts += 1
        item.status = status
        item.rows_loaded = rows
        item.last_error = error[:4000] if error else None
        item.done_at = utc_now() if status in BackfillStatus.FINISHED else None
        item.run_id = run.id if run is not None else None

    # -----------------------------
    # MF_BACKFILL
    # -----------------------------
    @staticmethod
    def fund_codes(db: Session) -> list[str]:
        """AMFI codes of the active shared funds - held ones first."""
        held = {
            master_id
            for (master_id,) in db.query(InvestmentHolding.investment_id).distinct().all()
        }
        funds = (
            db.query(InvestmentMaster.id, InvestmentMaster.amfi_code)
            .filter(
                InvestmentMaster.investment_type == InvestmentType.MF,
                InvestmentMaster.user_id.is_(None),
                InvestmentMaster.is_active.is_(True),
                InvestmentMaster.amfi_code.isnot(None),
            )
            .order_by(InvestmentMaster.amfi_code)
            .all()
        )
        return [code for master_id, code in funds if master_id in held] + [
            code for master_id, code in funds if master_id not in held
        ]

    @staticmethod
    def run_funds(
        db: Session,
        feeds: MarketDataFeeds,
        result: JobResult,
        run: MarketDataSyncRun | None = None,
        years: int | None = None,
        limit: int | None = None,
        today: date | None = None,
    ):
        today = today or today_ist()
        start = history_start(today, years or DEFAULT_HISTORY_YEARS)
        codes = MarketDataBackfillService.fund_codes(db)
        MarketDataBackfillService.add_items(db, SyncJobType.MF_BACKFILL, codes)

        order = {code: position for position, code in enumerate(codes)}
        items = sorted(
            MarketDataBackfillService.items_to_load(db, SyncJobType.MF_BACKFILL),
            key=lambda item: (order.get(item.item_key, len(order)), item.item_key),
        )
        if limit:
            items = items[:limit]

        masters = {
            master.amfi_code: master
            for master in db.query(InvestmentMaster).filter(
                InvestmentMaster.investment_type == InvestmentType.MF,
                InvestmentMaster.user_id.is_(None),
                InvestmentMaster.amfi_code.in_([item.item_key for item in items]),
            )
        }
        result.data_date = today
        for position, item in enumerate(items):
            if position:
                feeds.pause()
            MarketDataBackfillService.load_fund(db, feeds, result, run, item, masters.get(item.item_key), start)
            if run is not None:
                MarketDataRunService.touch(db, run)

    @staticmethod
    def load_fund(db, feeds, result, run, item, master, start: date):
        code = item.item_key
        if master is None:
            MarketDataBackfillService.finish_item(item, BackfillStatus.SKIPPED, run, error="No shared fund with this AMFI code.")
            db.commit()
            return
        try:
            scheme = parse_scheme(feeds.mfapi_scheme(code), code)
            if scheme is None or not scheme.navs:
                MarketDataBackfillService.finish_item(item, BackfillStatus.SKIPPED, run, error="No NAV history.")
                db.commit()
                return
            rows = [
                PriceHistoryService.price_row(master.id, PriceMarket.NAV, point.nav_date, point.nav, PriceSource.MFAPI)
                for point in scheme.navs
                if point.nav_date >= start
            ]
            written = PriceHistoryService.upsert(db, rows)
            result.rows_read += len(scheme.navs)
            result.prices_upserted += written
            PriceHistoryService.update_history_from(db, [master.id])
            if master.last_price is None:
                PriceHistoryService.refresh_latest(db, [master.id])
            MarketDataBackfillService.finish_item(item, BackfillStatus.DONE, run, rows=len(rows))
            db.commit()
        except Exception as error:
            db.rollback()
            MarketDataBackfillService.finish_item(item, BackfillStatus.FAILED, run, error=f"{type(error).__name__}: {error}")
            db.commit()
            result.warn(SyncWarning.ITEM_FAILED, f"NAV history of {code}: {error}", failed=True, item_key=code)

    # -----------------------------
    # STOCK_BACKFILL
    # -----------------------------
    @staticmethod
    def stock_keys(today: date, years: int) -> list[str]:
        """Weekdays of the history (up to the day before today) on both exchanges."""
        days = weekdays_between(history_start(today, years), previous_weekday(today))
        return [
            stock_item_key(market, day)
            for day in days
            for market in PriceMarket.EXCHANGES
        ]

    @staticmethod
    def run_stocks(
        db: Session,
        feeds: MarketDataFeeds,
        result: JobResult,
        run: MarketDataSyncRun | None = None,
        years: int | None = None,
        limit: int | None = None,
        today: date | None = None,
    ):
        today = today or today_ist()
        years = years or DEFAULT_HISTORY_YEARS
        MarketDataBackfillService.add_items(
            db, SyncJobType.STOCK_BACKFILL, MarketDataBackfillService.stock_keys(today, years)
        )
        start = history_start(today, years)
        items = [
            item
            for item in MarketDataBackfillService.items_to_load(db, SyncJobType.STOCK_BACKFILL)
            if parse_stock_item_key(item.item_key)[1] >= start
        ]
        # newest first - the recent history is there soonest
        items.sort(key=lambda item: (parse_stock_item_key(item.item_key)[1], item.item_key), reverse=True)
        if limit:
            items = items[:limit]

        index = MasterSyncService.load_index(db)
        priced = set()
        result.data_date = today
        for position, item in enumerate(items):
            if position:
                feeds.pause()
            market, day = parse_stock_item_key(item.item_key)
            try:
                failed_before = result.failed
                loaded = StockSyncService.load_bhavcopy(
                    db, feeds, index, market, day, result, create_masters=False, warn_missing=False
                )
                if loaded is None:
                    if result.failed > failed_before:
                        message = result.warnings[-1]["message"] if result.warnings else "failed"
                        db.rollback()
                        MarketDataBackfillService.finish_item(item, BackfillStatus.FAILED, run, error=message)
                    else:
                        MarketDataBackfillService.finish_item(item, BackfillStatus.SKIPPED, run, error="No bhavcopy (holiday).")
                else:
                    priced.update(loaded)
                    MarketDataBackfillService.finish_item(item, BackfillStatus.DONE, run, rows=len(loaded))
                db.commit()
            except Exception as error:
                db.rollback()
                MarketDataBackfillService.finish_item(item, BackfillStatus.FAILED, run, error=f"{type(error).__name__}: {error}")
                db.commit()
                result.warn(SyncWarning.ITEM_FAILED, f"Bhavcopy {item.item_key}: {error}", failed=True, item_key=item.item_key)
                index = MasterSyncService.load_index(db)
            if run is not None:
                MarketDataRunService.touch(db, run)

        if priced:
            PriceHistoryService.update_history_from(db, priced)
            without_price = [
                master_id
                for (master_id,) in db.query(InvestmentMaster.id).filter(
                    InvestmentMaster.id.in_(list(priced)),
                    InvestmentMaster.last_price.is_(None),
                )
            ]
            PriceHistoryService.refresh_latest(db, without_price)
            db.commit()
