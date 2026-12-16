"""
Automatic posting of recurring transactions.

Runs in the API process (started from app.main on startup) every
RECURRING_SCHEDULER_INTERVAL_MINUTES (default 60) minutes:

    RECURRING_SCHEDULER_ENABLED=false   -> disable (e.g. when cron is used)
    RECURRING_SCHEDULER_INTERVAL_MINUTES=15

It can also be run once from cron / a task scheduler:

    python -m app.jobs.recurring_transaction_job

Running it more often than needed is harmless - only occurrences that are
due and not yet posted are posted, and overlapping runs never post twice.
"""
import asyncio
import logging
import os
from contextlib import suppress
from datetime import date

from app.constants.recurring_transaction import (
    DEFAULT_SCHEDULER_INTERVAL_MINUTES,
    SCHEDULER_ENABLED_ENV,
    SCHEDULER_INTERVAL_ENV,
)
from app.database import SessionLocal
from app.services.recurring_transaction_posting_service import (
    RecurringTransactionPostingService,
)

logger = logging.getLogger(__name__)


# -----------------------------
# Settings
# -----------------------------
def is_scheduler_enabled() -> bool:
    value = os.getenv(SCHEDULER_ENABLED_ENV, "true")
    return value.strip().lower() not in ("0", "false", "no", "off")


def get_interval_seconds() -> int:
    try:
        minutes = float(
            os.getenv(SCHEDULER_INTERVAL_ENV, DEFAULT_SCHEDULER_INTERVAL_MINUTES)
        )
    except ValueError:
        minutes = DEFAULT_SCHEDULER_INTERVAL_MINUTES
    # at least once a minute
    return max(int(minutes * 60), 60)


# -----------------------------
# One run (all users)
# -----------------------------
def run_recurring_transactions(today: date | None = None):
    db = SessionLocal()
    try:
        result = RecurringTransactionPostingService.process_due(db, today=today)
    finally:
        db.close()

    if result["transactions_created"] or result["failed_count"]:
        logger.info(
            "Recurring transactions run %s: %s posted, %s completed, %s failed",
            result["run_date"],
            result["transactions_created"],
            result["completed_count"],
            result["failed_count"],
        )
    return result


# -----------------------------
# Background scheduler
# -----------------------------
async def recurring_transaction_scheduler(interval_seconds: int):
    """Runs immediately, then every interval. Never stops on errors."""
    while True:
        try:
            # DB work is blocking - keep it off the event loop
            await asyncio.to_thread(run_recurring_transactions)
        except Exception:
            logger.exception("Recurring transactions run failed")
        await asyncio.sleep(interval_seconds)


def start_recurring_scheduler():
    if not is_scheduler_enabled():
        logger.info("Recurring transaction scheduler is disabled")
        return None

    interval_seconds = get_interval_seconds()
    logger.info(
        "Recurring transaction scheduler started (every %s seconds)",
        interval_seconds,
    )
    return asyncio.create_task(
        recurring_transaction_scheduler(interval_seconds)
    )


async def stop_recurring_scheduler(task):
    if task is None:
        return
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    summary = run_recurring_transactions()
    print(
        f"Run date {summary['run_date']}: "
        f"{summary['transactions_created']} transactions posted for "
        f"{summary['recurring_processed']} recurring transactions, "
        f"{summary['completed_count']} completed, "
        f"{summary['failed_count']} failed"
    )
