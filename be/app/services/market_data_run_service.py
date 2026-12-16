import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.constants.market_data import (
    MAX_RUN_WARNINGS,
    RUN_STALE_MINUTES,
    BackfillStatus,
    SyncJobType,
    SyncStatus,
)
from app.models.market_data import MarketDataBackfillItem, MarketDataSyncRun

# Counters of a run (market_data_sync_runs columns)
COUNTERS = (
    "rows_read",
    "masters_created",
    "masters_updated",
    "masters_merged",
    "masters_deactivated",
    "prices_upserted",
    "conflicts",
)


class JobAlreadyRunning(Exception):
    """A run of the job type is RUNNING - one at a time."""

    def __init__(self, job_type: str):
        super().__init__(f"{job_type} is already running.")
        self.job_type = job_type


@dataclass
class JobResult:
    """What a job did - stored on its run when it finishes."""

    rows_read: int = 0
    masters_created: int = 0
    masters_updated: int = 0
    masters_merged: int = 0
    masters_deactivated: int = 0
    prices_upserted: int = 0
    conflicts: int = 0
    # items / files that failed - the run is PARTIAL
    failed: int = 0
    data_date: object = None
    warnings: list = field(default_factory=list)

    def warn(self, warning_type: str, message: str, failed: bool = False, **details):
        if failed:
            self.failed += 1
        if len(self.warnings) < MAX_RUN_WARNINGS:
            self.warnings.append({"type": warning_type, "message": message, **details})


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """Naive datetimes (SQLite) are UTC."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class MarketDataRunService:
    """
    Runs of the market data jobs (market_data_sync_runs): started RUNNING,
    finished SUCCESS / PARTIAL (some items failed) / FAILED.

    One RUNNING run per job type (unique index) - starting a second one
    raises JobAlreadyRunning. A run not touched for RUN_STALE_MINUTES
    (the API was stopped in the middle) is marked FAILED, so the job can
    run again.
    """

    # -----------------------------
    # Start / heartbeat / finish
    # -----------------------------
    @staticmethod
    def fail_stale_runs(db: Session, now: datetime | None = None) -> int:
        now = now or utc_now()
        limit = now - timedelta(minutes=RUN_STALE_MINUTES)
        stale = [
            run
            for run in db.query(MarketDataSyncRun).filter(MarketDataSyncRun.status == SyncStatus.RUNNING).all()
            if as_utc(run.updated_at or run.started_at) < limit
        ]
        for run in stale:
            MarketDataRunService.close(
                run,
                SyncStatus.FAILED,
                now,
                error_message=f"Stopped - not updated for {RUN_STALE_MINUTES} minutes (API restarted?).",
            )
        if stale:
            db.commit()
        return len(stale)

    @staticmethod
    def start(
        db: Session,
        job_type: str,
        trigger_type: str,
        user_id=None,
        data_date=None,
        from_date=None,
        to_date=None,
    ) -> MarketDataSyncRun:
        MarketDataRunService.fail_stale_runs(db)
        now = utc_now()
        run = MarketDataSyncRun(
            job_type=job_type,
            trigger_type=trigger_type,
            triggered_by=user_id,
            status=SyncStatus.RUNNING,
            data_date=data_date,
            from_date=from_date,
            to_date=to_date,
            started_at=now,
            updated_at=now,
        )
        db.add(run)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise JobAlreadyRunning(job_type)
        db.refresh(run)
        return run

    @staticmethod
    def touch(db: Session, run: MarketDataSyncRun):
        """Heartbeat of a long run (history loads) - it is not taken as stopped."""
        run.updated_at = utc_now()
        db.commit()

    @staticmethod
    def close(run: MarketDataSyncRun, status: str, now: datetime, error_message: str | None = None):
        run.status = status
        run.completed_at = now
        run.updated_at = now
        run.duration_ms = max(int((now - as_utc(run.started_at)).total_seconds() * 1000), 0)
        if error_message:
            run.error_message = error_message[:4000]

    @staticmethod
    def finish(db: Session, run: MarketDataSyncRun, result: JobResult, error: Exception | None = None):
        for counter in COUNTERS:
            setattr(run, counter, getattr(result, counter))
        if result.data_date is not None:
            run.data_date = result.data_date
        run.warnings = result.warnings or None

        if error is not None:
            status = SyncStatus.FAILED
        elif result.failed:
            status = SyncStatus.PARTIAL
        else:
            status = SyncStatus.SUCCESS
        MarketDataRunService.close(
            run,
            status,
            utc_now(),
            error_message=f"{type(error).__name__}: {error}" if error is not None else None,
        )
        db.commit()
        return run

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def get(db: Session, run_id):
        return db.get(MarketDataSyncRun, run_id)

    @staticmethod
    def running(db: Session, job_types=None) -> list[MarketDataSyncRun]:
        query = db.query(MarketDataSyncRun).filter(MarketDataSyncRun.status == SyncStatus.RUNNING)
        if job_types:
            query = query.filter(MarketDataSyncRun.job_type.in_(job_types))
        return query.all()

    @staticmethod
    def get_page(db: Session, job_type=None, status=None, page: int = 1, page_size: int = 20) -> dict:
        """Newest first."""
        query = db.query(MarketDataSyncRun)
        if job_type:
            query = query.filter(MarketDataSyncRun.job_type == job_type)
        if status:
            query = query.filter(MarketDataSyncRun.status == status)
        total = query.count()
        items = (
            query.order_by(MarketDataSyncRun.started_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total else 0,
        }

    @staticmethod
    def last_success_times(db: Session) -> dict:
        """
        {job type: start of its latest SUCCESS run} - the scheduler runs a
        job again until it succeeds (a PARTIAL run, e.g. today's bhavcopy
        not published yet, is tried again).
        """
        rows = (
            db.query(MarketDataSyncRun.job_type, func.max(MarketDataSyncRun.started_at))
            .filter(MarketDataSyncRun.status == SyncStatus.SUCCESS)
            .group_by(MarketDataSyncRun.job_type)
            .all()
        )
        return {job_type: as_utc(started) for job_type, started in rows}

    @staticmethod
    def job_summaries(db: Session) -> list[dict]:
        """Per job type: its latest run, latest successful run and running run."""
        summaries = []
        for job_type in SyncJobType.ALL:
            runs = db.query(MarketDataSyncRun).filter(MarketDataSyncRun.job_type == job_type)
            last_run = runs.order_by(MarketDataSyncRun.started_at.desc()).first()
            last_success = (
                runs.filter(MarketDataSyncRun.status.in_([SyncStatus.SUCCESS, SyncStatus.PARTIAL]))
                .order_by(MarketDataSyncRun.started_at.desc())
                .first()
            )
            running = runs.filter(MarketDataSyncRun.status == SyncStatus.RUNNING).first()
            summaries.append({
                "job_type": job_type,
                "is_running": running is not None,
                "running_run_id": running.id if running else None,
                "last_run": last_run,
                "last_success_at": last_success.completed_at if last_success else None,
            })
        return summaries

    @staticmethod
    def backfill_progress(db: Session) -> list[dict]:
        """Per history load: its items by status."""
        counts = dict(
            ((job_type, status), count)
            for job_type, status, count in db.query(
                MarketDataBackfillItem.job_type,
                MarketDataBackfillItem.status,
                func.count(),
            )
            .group_by(MarketDataBackfillItem.job_type, MarketDataBackfillItem.status)
            .all()
        )
        progress = []
        for job_type in SyncJobType.BACKFILLS:
            by_status = {status: counts.get((job_type, status), 0) for status in BackfillStatus.ALL}
            progress.append({
                "job_type": job_type,
                "total": sum(by_status.values()),
                "pending": by_status[BackfillStatus.PENDING],
                "done": by_status[BackfillStatus.DONE],
                "skipped": by_status[BackfillStatus.SKIPPED],
                "failed": by_status[BackfillStatus.FAILED],
            })
        return progress
