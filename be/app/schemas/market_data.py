from datetime import date, datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.constants.market_data import (
    DEFAULT_HISTORY_YEARS,
    MAX_HISTORY_YEARS,
    SYNC_ALL,
    AssetClass,
    SyncJobType,
)

# Jobs the refresh button can start (history loads: /market-data/backfill)
RefreshJob = Literal[
    SyncJobType.MF_DAILY,
    SyncJobType.STOCK_MASTER,
    SyncJobType.STOCK_DAILY,
    SYNC_ALL,
]


class MarketDataSyncRequest(BaseModel):
    """Refresh of the master page. ALL: stock lists, stock prices, fund NAVs."""
    job_type: RefreshJob = SYNC_ALL
    # STOCK_DAILY only: load this trading day (default: catch up)
    data_date: Optional[date] = None


class MarketDataBackfillRequest(BaseModel):
    """One-time history load."""
    asset: Literal[AssetClass.MF, AssetClass.STOCK]
    years: int = Field(DEFAULT_HISTORY_YEARS, ge=1, le=MAX_HISTORY_YEARS)
    # items (schemes / bhavcopies) to load in this run - the rest next time
    limit: Optional[int] = Field(None, ge=1)


class SyncRunResponse(BaseModel):
    id: UUID
    job_type: str
    trigger_type: str
    triggered_by: Optional[int] = None
    status: str
    data_date: Optional[date] = None
    from_date: Optional[date] = None
    to_date: Optional[date] = None
    rows_read: int = 0
    masters_created: int = 0
    masters_updated: int = 0
    masters_merged: int = 0
    masters_deactivated: int = 0
    prices_upserted: int = 0
    conflicts: int = 0
    warnings_count: int = 0
    error_message: Optional[str] = None
    started_at: datetime
    completed_at: Optional[datetime] = None
    duration_ms: Optional[int] = None

    class Config:
        from_attributes = True


class SyncRunDetail(SyncRunResponse):
    warnings: list[dict] = []


class SyncRunPage(BaseModel):
    items: list[SyncRunResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class SyncStartResponse(BaseModel):
    """Runs started - they run in the background (poll /sync-runs/{id})."""
    runs: list[SyncRunResponse]


class JobStatus(BaseModel):
    job_type: str
    is_running: bool
    running_run_id: Optional[UUID] = None
    last_run: Optional[SyncRunResponse] = None
    # latest SUCCESS / PARTIAL run
    last_success_at: Optional[datetime] = None


class MarketStatus(BaseModel):
    market: str
    latest_price_date: Optional[date] = None


class MastersSummary(BaseModel):
    mutual_funds: int = 0
    stocks: int = 0
    with_price: int = 0
    without_price: int = 0


class BackfillProgress(BaseModel):
    job_type: str
    total: int = 0
    pending: int = 0
    done: int = 0
    skipped: int = 0
    failed: int = 0


class MarketDataStatusResponse(BaseModel):
    as_of: datetime
    # the signed in user can refresh / load history (admin)
    can_manage: bool = False
    jobs: list[JobStatus]
    markets: list[MarketStatus]
    masters: MastersSummary
    backfills: list[BackfillProgress]
