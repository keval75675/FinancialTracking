import logging

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.constants.investment_type import InvestmentType
from app.constants.market_data import (
    SyncJobType,
    SyncStatus,
)
from app.market_data.feeds import MarketDataFeeds
from app.models.investment_master import InvestmentMaster
from app.services.market_data_backfill_service import MarketDataBackfillService
from app.services.market_data_run_service import (
    JobAlreadyRunning,
    JobResult,
    MarketDataRunService,
    utc_now,
)
from app.services.mutual_fund_sync_service import MutualFundSyncService
from app.services.price_history_service import PriceHistoryService
from app.services.stock_sync_service import StockSyncService

logger = logging.getLogger(__name__)


def run_mf_daily(db, feeds, result, run, params):
    MutualFundSyncService.run_daily(db, feeds, result)


def run_stock_master(db, feeds, result, run, params):
    StockSyncService.run_master(db, feeds, result)


def run_stock_daily(db, feeds, result, run, params):
    day = params.get("day")
    StockSyncService.run_daily(db, feeds, result, days=[day] if day else None)


def run_mf_backfill(db, feeds, result, run, params):
    MarketDataBackfillService.run_funds(
        db, feeds, result, run=run, years=params.get("years"), limit=params.get("limit")
    )


def run_stock_backfill(db, feeds, result, run, params):
    MarketDataBackfillService.run_stocks(
        db, feeds, result, run=run, years=params.get("years"), limit=params.get("limit")
    )


# What each job type runs: function(db, feeds, result, run, params)
JOB_RUNNERS = {
    SyncJobType.MF_DAILY: run_mf_daily,
    SyncJobType.STOCK_MASTER: run_stock_master,
    SyncJobType.STOCK_DAILY: run_stock_daily,
    SyncJobType.MF_BACKFILL: run_mf_backfill,
    SyncJobType.STOCK_BACKFILL: run_stock_backfill,
}


class MarketDataService:
    """
    Runs of the market data jobs - from the refresh button (started here,
    run in the background), the scheduler and the CLI (started and run
    right away).

    A run is started (RUNNING) before its job runs, so a second refresh
    is refused (409) while one runs. Each job runs in its own database
    session; an error fails the run (FAILED, with the error), never the
    caller.
    """

    @staticmethod
    def start_runs(db: Session, job_types: list[str], trigger_type: str, user_id=None, **dates) -> list:
        """
        Starts a run per job type - none when one of them already runs
        (JobAlreadyRunning).
        """
        MarketDataRunService.fail_stale_runs(db)
        running = MarketDataRunService.running(db, job_types)
        if running:
            raise JobAlreadyRunning(running[0].job_type)
        runs = []
        try:
            for job_type in job_types:
                runs.append(MarketDataRunService.start(db, job_type, trigger_type, user_id, **dates))
        except JobAlreadyRunning:
            # started at the same time by someone else - undo the started ones
            for run in runs:
                MarketDataRunService.finish(db, run, JobResult(), RuntimeError("Not run - another run started."))
            raise
        return runs

    @staticmethod
    def execute(session_factory, run_id, feeds: MarketDataFeeds | None = None, **params) -> str:
        """Runs the job of a started run. Returns its final status."""
        db = session_factory()
        own_feeds = feeds is None
        feeds = feeds or MarketDataFeeds()
        try:
            run = MarketDataRunService.get(db, run_id)
            if run is None or run.status != SyncStatus.RUNNING:
                return run.status if run is not None else None
            result = JobResult()
            try:
                JOB_RUNNERS[run.job_type](db, feeds, result, run, params)
            except Exception as error:
                logger.exception("Market data job %s failed", run.job_type)
                db.rollback()
                MarketDataRunService.finish(db, run, result, error)
            else:
                MarketDataRunService.finish(db, run, result)
            return run.status
        finally:
            if own_feeds:
                feeds.close()
            db.close()

    @staticmethod
    def execute_all(session_factory, run_ids, feeds: MarketDataFeeds | None = None, **params) -> list[str]:
        """One after the other (the refresh button's background task)."""
        return [
            MarketDataService.execute(session_factory, run_id, feeds=feeds, **params)
            for run_id in run_ids
        ]

    @staticmethod
    def run_job(session_factory, job_type: str, trigger_type: str, user_id=None, feeds=None, **params) -> str:
        """Starts and runs a job now (scheduler / CLI) - JobAlreadyRunning when one runs."""
        db = session_factory()
        try:
            run = MarketDataRunService.start(db, job_type, trigger_type, user_id)
            run_id = run.id
        finally:
            db.close()
        return MarketDataService.execute(session_factory, run_id, feeds=feeds, **params)

    # -----------------------------
    # Status (refresh panel)
    # -----------------------------
    @staticmethod
    def masters_summary(db: Session) -> dict:
        query = db.query(InvestmentMaster).filter(
            InvestmentMaster.investment_type.in_(InvestmentType.MARKET_DATA),
            InvestmentMaster.is_active.is_(True),
        )
        counts = dict(
            query.with_entities(InvestmentMaster.investment_type, func.count())
            .group_by(InvestmentMaster.investment_type)
            .all()
        )
        with_price = query.filter(InvestmentMaster.last_price.isnot(None)).count()
        total = sum(counts.values())
        return {
            "mutual_funds": counts.get(InvestmentType.MF, 0),
            "stocks": counts.get(InvestmentType.STOCK, 0),
            "with_price": with_price,
            "without_price": total - with_price,
        }

    @staticmethod
    def status(db: Session) -> dict:
        latest = PriceHistoryService.latest_dates(db)
        return {
            "as_of": utc_now(),
            "jobs": MarketDataRunService.job_summaries(db),
            "markets": [
                {"market": market, "latest_price_date": latest.get(market)}
                for market in sorted(latest)
            ],
            "masters": MarketDataService.masters_summary(db),
            "backfills": MarketDataRunService.backfill_progress(db),
        }
