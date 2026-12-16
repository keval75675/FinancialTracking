from datetime import timedelta

from sqlalchemy.orm import Session

from app.constants.market_data import (
    AMFI_NAV_URL,
    PriceMarket,
    PriceSource,
)
from app.market_data.amfi_parser import parse_nav_all
from app.market_data.feeds import MarketDataFeeds
from app.market_data.http_client import MarketDataDownloadError
from app.services.market_data_run_service import JobResult, utc_now
from app.services.master_sync_service import MasterSyncService
from app.services.price_history_service import PriceHistoryService
from app.utils.market_calendar import today_ist

# Latest prices are worked out from the prices of the last days only
REFRESH_LOOKBACK_DAYS = 30


class MutualFundSyncService:
    """
    MF_DAILY - AMFI NAVAll.txt (every scheme with its latest NAV):
      - funds already in the master list (any plan / option) are updated
        and get their NAV; new Direct + Growth schemes are added (not the
        ETFs traded on an exchange - they are stocks)
      - NAV of the day in investment_price_history, latest NAV on the
        master
      - AMFI funds missing from the list are set inactive after some days
    One transaction - a failed run changes nothing.
    """

    @staticmethod
    def run_daily(db: Session, feeds: MarketDataFeeds, result: JobResult, today=None):
        today = today or today_ist()
        text = feeds.amfi_nav_all()
        if text is None:
            raise MarketDataDownloadError(AMFI_NAV_URL, "file not found")
        schemes = parse_nav_all(text)
        result.rows_read = len(schemes)
        if not schemes:
            raise ValueError("The AMFI NAV list has no scheme.")

        now = utc_now()
        index = MasterSyncService.load_index(db)
        seen = set()
        prices = []
        nav_dates = {}
        for scheme in schemes:
            master = MasterSyncService.save_fund(db, index, scheme, result, now)
            if master is None:
                continue
            seen.add(master.id)
            if scheme.nav is not None and scheme.nav_date is not None:
                prices.append(
                    PriceHistoryService.price_row(
                        master.id, PriceMarket.NAV, scheme.nav_date, scheme.nav, PriceSource.AMFI
                    )
                )
                nav_dates[master.id] = max(scheme.nav_date, nav_dates.get(master.id, scheme.nav_date))
        db.flush()

        result.prices_upserted += PriceHistoryService.upsert(db, prices)
        if nav_dates:
            result.data_date = max(nav_dates.values())
            MutualFundSyncService.refresh_latest(db, nav_dates)

        MasterSyncService.deactivate_missing_funds(db, seen, today, len(schemes), result)
        db.commit()

    @staticmethod
    def refresh_latest(db: Session, nav_dates: dict):
        """
        Latest NAV of the funds priced: the recent ones from the last days
        of prices (small query), the few with an old NAV (wound up) from
        their whole history.
        """
        since = max(nav_dates.values()) - timedelta(days=REFRESH_LOOKBACK_DAYS)
        recent = [master_id for master_id, day in nav_dates.items() if day >= since]
        old = [master_id for master_id, day in nav_dates.items() if day < since]
        PriceHistoryService.refresh_latest(db, recent, since=since)
        PriceHistoryService.refresh_latest(db, old)
