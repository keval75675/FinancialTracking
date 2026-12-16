from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.constants.market_data import (
    DAILY_JOBS,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    SYNC_ALL,
    AssetClass,
    SyncJobType,
    SyncStatus,
    SyncTrigger,
)
from app.database import SessionLocal
from app.dependencies import get_admin_user, get_current_user, get_is_admin
from app.schemas.market_data import (
    MarketDataBackfillRequest,
    MarketDataStatusResponse,
    MarketDataSyncRequest,
    SyncRunDetail,
    SyncRunPage,
    SyncStartResponse,
)
from app.services.market_data_run_service import JobAlreadyRunning, MarketDataRunService
from app.services.market_data_service import MarketDataService

router = APIRouter()

BACKFILL_JOBS = {
    AssetClass.MF: SyncJobType.MF_BACKFILL,
    AssetClass.STOCK: SyncJobType.STOCK_BACKFILL,
}


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session_factory():
    """Sessions of the jobs run in the background (they outlive the request)."""
    return SessionLocal


def get_feeds():
    """Sources of the jobs - None: the real ones (the tests give fakes)."""
    return None


def map_run(run) -> dict:
    return {
        **{column.name: getattr(run, column.name) for column in run.__table__.columns},
        "warnings_count": len(run.warnings or []),
        "warnings": run.warnings or [],
    }


def start(db: Session, job_types: list[str], user_id, **dates):
    try:
        return MarketDataService.start_runs(db, job_types, SyncTrigger.MANUAL, user_id, **dates)
    except JobAlreadyRunning as error:
        raise HTTPException(status_code=409, detail=str(error))


# -----------------------------
# Status
# -----------------------------
@router.get(
    "/status",
    response_model=MarketDataStatusResponse,
)
def get_status(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
    is_admin: bool = Depends(get_is_admin),
):
    """
    Refresh panel: jobs (last run / running), latest prices per market,
    masters, history loads - and whether the user may start the jobs.
    """
    status = MarketDataService.status(db)
    status["can_manage"] = is_admin
    for job in status["jobs"]:
        job["last_run"] = map_run(job["last_run"]) if job["last_run"] is not None else None
    return status


# -----------------------------
# Refresh / history load (admin)
# -----------------------------
@router.post(
    "/sync",
    response_model=SyncStartResponse,
    status_code=202,
)
def sync(
    data: MarketDataSyncRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_admin_user),
    session_factory=Depends(get_session_factory),
    feeds=Depends(get_feeds),
):
    """
    Refresh button of the master page. The runs are started (409 when one
    of them already runs) and run in the background, one after the other.
    """
    job_types = DAILY_JOBS if data.job_type == SYNC_ALL else [data.job_type]
    params = {}
    if data.data_date is not None:
        if data.job_type != SyncJobType.STOCK_DAILY:
            raise HTTPException(status_code=400, detail="data_date is for STOCK_DAILY only.")
        params["day"] = data.data_date

    runs = start(db, job_types, user_id, data_date=data.data_date)
    background_tasks.add_task(
        MarketDataService.execute_all,
        session_factory,
        [run.id for run in runs],
        feeds,
        **params,
    )
    return {"runs": [map_run(run) for run in runs]}


@router.post(
    "/backfill",
    response_model=SyncStartResponse,
    status_code=202,
)
def backfill(
    data: MarketDataBackfillRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_admin_user),
    session_factory=Depends(get_session_factory),
    feeds=Depends(get_feeds),
):
    """
    One-time history load (years of NAVs / bhavcopies) - runs in the
    background, resumes where the last load stopped.
    """
    runs = start(db, [BACKFILL_JOBS[data.asset]], user_id)
    background_tasks.add_task(
        MarketDataService.execute_all,
        session_factory,
        [run.id for run in runs],
        feeds,
        years=data.years,
        limit=data.limit,
    )
    return {"runs": [map_run(run) for run in runs]}


# -----------------------------
# Runs
# -----------------------------
@router.get(
    "/sync-runs",
    response_model=SyncRunPage,
)
def get_runs(
    job_type: Optional[Literal[tuple(SyncJobType.ALL)]] = None,
    status: Optional[Literal[tuple(SyncStatus.ALL)]] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Runs of the jobs, newest first."""
    result = MarketDataRunService.get_page(db, job_type, status, page, page_size)
    result["items"] = [map_run(run) for run in result["items"]]
    return result


@router.get(
    "/sync-runs/{run_id}",
    response_model=SyncRunDetail,
)
def get_run(
    run_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """One run with its warnings."""
    run = MarketDataRunService.get(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return map_run(run)
