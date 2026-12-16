"""
Market data jobs - prices of the mutual funds and stocks.

Runs in the API process (started from app.main on startup): every
MARKET_DATA_SCHEDULER_INTERVAL_MINUTES (default 30) the daily jobs that
are due are run (stocks first - an ETF traded on an exchange becomes a
stock before the fund list is read):

    STOCK_MASTER  NSE equity lists         due from 08:00 IST
    STOCK_DAILY   NSE / BSE bhavcopy       due from 19:00 IST
    MF_DAILY      AMFI NAV list            due from 23:00 IST

A job is due when it has not succeeded since its last due time - a
machine switched off at that time runs it when it starts (STOCK_DAILY
also loads the trading days it missed).

    MARKET_DATA_SCHEDULER_ENABLED=false       -> disable
    MARKET_DATA_SCHEDULER_INTERVAL_MINUTES=15
    MARKET_DATA_MF_DAILY_AT=22:30             (also _STOCK_MASTER_AT / _STOCK_DAILY_AT)

From the command line / a task scheduler:

    python -m app.jobs.market_data_job due            # the jobs that are due
    python -m app.jobs.market_data_job all            # every daily job now
    python -m app.jobs.market_data_job mf-daily
    python -m app.jobs.market_data_job stock-master
    python -m app.jobs.market_data_job stock-daily [--date 2025-06-13]
    python -m app.jobs.market_data_job backfill-mf [--years 5] [--limit 100]
    python -m app.jobs.market_data_job backfill-stocks [--years 5] [--limit 100]

The history loads (backfill-*) are never run by the scheduler.
"""
import argparse
import asyncio
import logging
import os
from contextlib import suppress
from datetime import date, datetime

from app.constants.market_data import (
    DAILY_JOBS,
    DEFAULT_HISTORY_YEARS,
    DEFAULT_JOB_TIMES,
    DEFAULT_SCHEDULER_INTERVAL_MINUTES,
    JOB_TIME_ENV,
    MAX_HISTORY_YEARS,
    SCHEDULER_ENABLED_ENV,
    SCHEDULER_INTERVAL_ENV,
    SyncJobType,
    SyncTrigger,
)
from app.database import SessionLocal
from app.services.market_data_run_service import JobAlreadyRunning, MarketDataRunService
from app.services.market_data_service import MarketDataService
from app.utils.market_calendar import is_due, now_ist, parse_time_of_day

logger = logging.getLogger(__name__)

# CLI command -> job type
COMMANDS = {
    "mf-daily": SyncJobType.MF_DAILY,
    "stock-master": SyncJobType.STOCK_MASTER,
    "stock-daily": SyncJobType.STOCK_DAILY,
    "backfill-mf": SyncJobType.MF_BACKFILL,
    "backfill-stocks": SyncJobType.STOCK_BACKFILL,
}


# -----------------------------
# Settings
# -----------------------------
def is_scheduler_enabled() -> bool:
    value = os.getenv(SCHEDULER_ENABLED_ENV, "true")
    return value.strip().lower() not in ("0", "false", "no", "off")


def get_interval_seconds() -> int:
    try:
        minutes = float(os.getenv(SCHEDULER_INTERVAL_ENV, DEFAULT_SCHEDULER_INTERVAL_MINUTES))
    except ValueError:
        minutes = DEFAULT_SCHEDULER_INTERVAL_MINUTES
    # at least once a minute
    return max(int(minutes * 60), 60)


def job_time(job_type: str):
    """Time of day (IST) from which the daily job is due."""
    return parse_time_of_day(os.getenv(JOB_TIME_ENV[job_type]), DEFAULT_JOB_TIMES[job_type])


# -----------------------------
# Due jobs
# -----------------------------
def due_jobs(last_success: dict, now: datetime) -> list[str]:
    """Daily jobs not succeeded since their last due time (DAILY_JOBS order)."""
    return [
        job_type
        for job_type in DAILY_JOBS
        if is_due(now, job_time(job_type), last_success.get(job_type))
    ]


def run_due_jobs(now: datetime | None = None, feeds=None) -> dict:
    """{job type: final status} of the jobs run (skipped when one already runs)."""
    now = now or now_ist()
    db = SessionLocal()
    try:
        MarketDataRunService.fail_stale_runs(db)
        due = due_jobs(MarketDataRunService.last_success_times(db), now)
    finally:
        db.close()

    statuses = {}
    for job_type in due:
        try:
            statuses[job_type] = MarketDataService.run_job(
                SessionLocal, job_type, SyncTrigger.SCHEDULER, feeds=feeds
            )
        except JobAlreadyRunning:
            logger.info("Market data job %s already running - skipped", job_type)
    if statuses:
        logger.info("Market data jobs run: %s", statuses)
    return statuses


# -----------------------------
# Background scheduler
# -----------------------------
async def market_data_scheduler(interval_seconds: int):
    """Runs immediately, then every interval. Never stops on errors."""
    while True:
        try:
            # downloads / DB work are blocking - keep them off the event loop
            await asyncio.to_thread(run_due_jobs)
        except Exception:
            logger.exception("Market data jobs run failed")
        await asyncio.sleep(interval_seconds)


def start_market_data_scheduler():
    if not is_scheduler_enabled():
        logger.info("Market data scheduler is disabled")
        return None

    interval_seconds = get_interval_seconds()
    logger.info("Market data scheduler started (every %s seconds)", interval_seconds)
    return asyncio.create_task(market_data_scheduler(interval_seconds))


async def stop_market_data_scheduler(task):
    if task is None:
        return
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


# -----------------------------
# Command line
# -----------------------------
def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m app.jobs.market_data_job",
        description="Market data jobs (prices of the mutual funds and stocks).",
    )
    parser.add_argument("command", choices=["due", "all", *COMMANDS])
    parser.add_argument("--date", type=date.fromisoformat, help="stock-daily: trading day (YYYY-MM-DD)")
    parser.add_argument("--years", type=int, default=DEFAULT_HISTORY_YEARS, help="backfill: years of history")
    parser.add_argument("--limit", type=int, help="backfill: items to load in this run")
    args = parser.parse_args(argv)
    if not 1 <= args.years <= MAX_HISTORY_YEARS:
        parser.error(f"--years must be between 1 and {MAX_HISTORY_YEARS}")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    return args


def main(argv=None, feeds=None) -> dict:
    args = parse_args(argv)
    if args.command == "due":
        return run_due_jobs(feeds=feeds)

    job_types = DAILY_JOBS if args.command == "all" else [COMMANDS[args.command]]
    params = {}
    if args.command == "stock-daily" and args.date:
        params["day"] = args.date
    if args.command.startswith("backfill"):
        params["years"] = args.years
        params["limit"] = args.limit

    statuses = {}
    for job_type in job_types:
        try:
            statuses[job_type] = MarketDataService.run_job(
                SessionLocal, job_type, SyncTrigger.CLI, feeds=feeds, **params
            )
        except JobAlreadyRunning as error:
            statuses[job_type] = f"SKIPPED ({error})"
    return statuses


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for job, status in main().items():
        print(f"{job}: {status}")
