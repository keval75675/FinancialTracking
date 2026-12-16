from datetime import timedelta

from sqlalchemy.orm import Session

from app.constants.market_data import (
    STOCK_CATCH_UP_DAYS,
    PriceMarket,
    SyncWarning,
)
from app.market_data.bhavcopy_parser import BhavcopyFormatError, parse_bhavcopy
from app.market_data.equity_list_parser import parse_equity_list, parse_sector_list
from app.market_data.feeds import MarketDataFeeds
from app.market_data.http_client import MarketDataDownloadError
from app.services.market_data_run_service import JobResult, utc_now
from app.services.master_sync_service import MasterIndex, MasterSyncService
from app.services.price_history_service import PriceHistoryService
from app.utils.market_calendar import catch_up_days, today_ist

# Latest prices are worked out from the prices of the last days only
REFRESH_LOOKBACK_DAYS = 30


class StockSyncService:
    """
    STOCK_MASTER - NSE equity lists (main board, SME, ETFs) + industry of
    the index lists: stocks added / updated (one master per ISIN).

    STOCK_DAILY - NSE and BSE bhavcopy of every trading day since the last
    one loaded (at most STOCK_CATCH_UP_DAYS): day end prices, stocks seen
    for the first time added (BSE only stocks, new listings), BSE codes
    added to the NSE stocks. Saved day by day.

    A bhavcopy that is not there (holiday / not published yet) is skipped
    with a warning; the latest day missing makes the run PARTIAL so the
    scheduler tries again.
    """

    # -----------------------------
    # STOCK_MASTER
    # -----------------------------
    @staticmethod
    def read_lists(feeds: MarketDataFeeds, result: JobResult) -> dict:
        """{ISIN: listed stock} - the first list with the ISIN wins."""
        listings = {}
        read = 0
        for url in feeds.equity_list_urls():
            try:
                text = feeds.download(url)
            except MarketDataDownloadError as error:
                result.warn(SyncWarning.DOWNLOAD_FAILED, str(error), failed=True, url=url)
                continue
            if text is None:
                result.warn(SyncWarning.FILE_MISSING, f"Equity list not found: {url}", url=url)
                continue
            stocks = parse_equity_list(text)
            if not stocks:
                result.warn(SyncWarning.FILE_UNREADABLE, f"No stock read from {url}", failed=True, url=url)
                continue
            read += 1
            for stock in stocks:
                listings.setdefault(stock.isin, stock)
        if read == 0:
            raise MarketDataDownloadError(", ".join(feeds.equity_list_urls()), "no equity list could be read")
        return listings

    @staticmethod
    def read_sectors(feeds: MarketDataFeeds, result: JobResult) -> dict:
        """{ISIN: industry} - optional, a missing list is a warning only."""
        sectors = {}
        for url in feeds.sector_list_urls():
            try:
                text = feeds.download(url)
            except MarketDataDownloadError as error:
                result.warn(SyncWarning.DOWNLOAD_FAILED, str(error), url=url)
                continue
            if text is None:
                result.warn(SyncWarning.FILE_MISSING, f"Sector list not found: {url}", url=url)
                continue
            for isin, industry in parse_sector_list(text).items():
                sectors.setdefault(isin, industry)
        return sectors

    @staticmethod
    def run_master(db: Session, feeds: MarketDataFeeds, result: JobResult, today=None):
        listings = StockSyncService.read_lists(feeds, result)
        sectors = StockSyncService.read_sectors(feeds, result)
        result.rows_read = len(listings)
        result.data_date = today or today_ist()

        now = utc_now()
        index = MasterSyncService.load_index(db)
        for stock in listings.values():
            MasterSyncService.save_stock(
                db,
                index,
                PriceMarket.NSE,
                result,
                now,
                isin=stock.isin,
                symbol=stock.symbol,
                series=stock.series,
                name=stock.name,
                official_name=True,
                sector=sectors.get(stock.isin),
            )
        db.commit()

    # -----------------------------
    # Bhavcopy of a day (daily job and history load)
    # -----------------------------
    @staticmethod
    def load_bhavcopy(
        db: Session,
        feeds: MarketDataFeeds,
        index: MasterIndex,
        market: str,
        day,
        result: JobResult,
        create_masters: bool = True,
        missing_is_failure: bool = False,
        warn_missing: bool = True,
    ):
        """
        Prices of one bhavcopy. Returns {master id: trade date} of the
        prices written, None when there was no file / it failed.
        create_masters False (history load): only known stocks are priced.
        """
        try:
            text = feeds.bhavcopy(market, day)
        except MarketDataDownloadError as error:
            result.warn(SyncWarning.DOWNLOAD_FAILED, str(error), failed=True, market=market, day=day.isoformat())
            return None
        if text is None:
            if not (warn_missing or missing_is_failure):
                return None
            result.warn(
                SyncWarning.FILE_MISSING,
                f"No {market} bhavcopy for {day.isoformat()} (holiday or not published yet).",
                failed=missing_is_failure,
                market=market,
                day=day.isoformat(),
            )
            return None
        try:
            prices = parse_bhavcopy(text, market, day)
        except BhavcopyFormatError as error:
            result.warn(SyncWarning.FILE_UNREADABLE, str(error), failed=True, market=market, day=day.isoformat())
            return None

        now = utc_now()
        rows = []
        priced = {}
        for price in prices:
            master = MasterSyncService.save_stock(
                db,
                index,
                market,
                result,
                now,
                isin=price.isin,
                symbol=price.code,
                series=price.series,
                name=price.name,
                create=create_masters and price.isin is not None,
            )
            if master is None:
                continue
            rows.append(
                PriceHistoryService.price_row(
                    master.id,
                    market,
                    price.trade_date,
                    price.close,
                    market,
                    open=price.open,
                    high=price.high,
                    low=price.low,
                    previous_close=price.previous_close,
                    volume=price.volume,
                )
            )
            priced[master.id] = price.trade_date
        db.flush()
        result.rows_read += len(prices)
        result.prices_upserted += PriceHistoryService.upsert(db, rows)
        return priced

    # -----------------------------
    # STOCK_DAILY
    # -----------------------------
    @staticmethod
    def days_to_load(db: Session, market: str, today) -> list:
        last = PriceHistoryService.latest_date(db, market, source=market)
        return catch_up_days(last, today, STOCK_CATCH_UP_DAYS)

    @staticmethod
    def run_daily(db: Session, feeds: MarketDataFeeds, result: JobResult, today=None, days=None):
        """days: trading days to load (default: catch up since the last one loaded)."""
        today = today or today_ist()
        index = MasterSyncService.load_index(db)
        priced = {}
        for market in PriceMarket.EXCHANGES:
            market_days = days or StockSyncService.days_to_load(db, market, today)
            for day in market_days:
                loaded = StockSyncService.load_bhavcopy(
                    db,
                    feeds,
                    index,
                    market,
                    day,
                    result,
                    # the latest day must come - the scheduler tries again
                    missing_is_failure=(days is None and day == market_days[-1]),
                )
                if loaded is None:
                    continue
                for master_id, trade_date in loaded.items():
                    priced[master_id] = max(trade_date, priced.get(master_id, trade_date))
                db.commit()

        if not priced:
            return
        latest_day = max(priced.values())
        result.data_date = latest_day
        PriceHistoryService.refresh_latest(
            db, list(priced), since=min(priced.values()) - timedelta(days=REFRESH_LOOKBACK_DAYS)
        )
        MasterSyncService.deactivate_missing_stocks(db, latest_day, result)
        db.commit()
