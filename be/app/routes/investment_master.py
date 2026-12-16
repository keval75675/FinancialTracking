from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.dependencies import get_current_user, get_is_admin
from app.constants.market_data import (
    DEFAULT_LOOKUP_LIMIT,
    DEFAULT_PAGE_SIZE,
    MAX_LOOKUP_LIMIT,
    MAX_PAGE_SIZE,
    MIN_LOOKUP_LENGTH,
    PriceInterval,
    PriceMarket,
)
from app.schemas.investment_master import (
    InvestmentFilterOptions,
    InvestmentLookupItem,
    InvestmentMasterCreate,
    InvestmentMasterPage,
    InvestmentMasterResponse,
    InvestmentMasterUpdate,
    InvestmentPriceHistoryResponse,
    ManualPriceRequest,
)
from typing import Literal, Optional

from app.services.investment_master_service import (
    InvestmentMasterService,
)
router = APIRouter()
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get(
    "",
    response_model=list[InvestmentMasterResponse],
)
def get_all(
    investment_type: Optional[str] = None,
    search: Optional[str] = None,
    is_active: Optional[bool] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Shared investments and the user's own."""
    return InvestmentMasterService.get_all(
        db,
        user_id,
        investment_type,
        search,
        is_active,
    )


@router.get(
    "/search",
    response_model=InvestmentMasterPage,
)
def search(
    search: Optional[str] = None,
    investment_type: Optional[str] = None,
    category: Optional[str] = None,
    amc_name: Optional[str] = None,
    exchange: Optional[str] = None,
    sector: Optional[str] = None,
    data_source: Optional[str] = None,
    plan_type: Optional[str] = None,
    option_type: Optional[str] = None,
    is_active: Optional[bool] = None,
    has_price: Optional[bool] = None,
    sort_by: Literal[tuple(InvestmentMasterService.SORT_COLUMNS)] = "name",
    sort_order: Literal["asc", "desc"] = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Master list - filtered, sorted and paged on the server. search: code,
    name, AMC, ISIN, AMFI code, NSE symbol, BSE code.
    """
    return InvestmentMasterService.search_page(
        db,
        user_id,
        search=search,
        investment_type=investment_type,
        category=category,
        amc_name=amc_name,
        exchange=exchange,
        sector=sector,
        data_source=data_source,
        plan_type=plan_type,
        option_type=option_type,
        is_active=is_active,
        has_price=has_price,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/lookup",
    response_model=list[InvestmentLookupItem],
)
def lookup(
    q: str = Query(..., min_length=MIN_LOOKUP_LENGTH),
    investment_type: Optional[str] = None,
    limit: int = Query(DEFAULT_LOOKUP_LIMIT, ge=1, le=MAX_LOOKUP_LIMIT),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Search as you type (holding form) - active investments, best matches first."""
    return InvestmentMasterService.lookup(db, user_id, q, investment_type, limit)


@router.get(
    "/filters",
    response_model=InvestmentFilterOptions,
)
def filters(
    investment_type: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Categories, AMCs, sectors, exchanges and sources of the masters."""
    return InvestmentMasterService.filter_options(db, user_id, investment_type)


def get_investment_or_404(db: Session, investment_id, user_id):
    investment = InvestmentMasterService.get_by_id(db, investment_id, user_id)
    if not investment:
        raise HTTPException(
            status_code=404,
            detail="Investment not found",
        )
    return investment


@router.get(
    "/{investment_id}/prices",
    response_model=InvestmentPriceHistoryResponse,
)
def get_prices(
    investment_id: UUID,
    market: Optional[Literal[tuple(PriceMarket.ALL)]] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    interval: Literal[tuple(PriceInterval.ALL)] = PriceInterval.DAY,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Day end prices for the chart - the NAV / exchange of the investment
    and the last year by default. WEEK / MONTH: last price of each period.
    """
    investment = get_investment_or_404(db, investment_id, user_id)
    return InvestmentMasterService.get_prices(db, investment, market, from_date, to_date, interval)


@router.put(
    "/{investment_id}/price",
    response_model=InvestmentMasterResponse,
)
def set_price(
    investment_id: UUID,
    data: ManualPriceRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
    is_admin: bool = Depends(get_is_admin),
):
    """
    Price entered by hand - funds / stocks that are in no market data
    list (own ones, shared ones by an admin).
    """
    investment = get_investment_or_404(db, investment_id, user_id)
    return InvestmentMasterService.set_manual_price(db, investment, data, user_id, is_admin)


@router.get(
    "/{investment_id}",
    response_model=InvestmentMasterResponse,
)
def get_by_id(
    investment_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    investment = InvestmentMasterService.get_by_id(
        db,
        investment_id,
        user_id,
    )

    if not investment:
        raise HTTPException(
            status_code=404,
            detail="Investment not found",
        )

    return investment


@router.post(
    "",
    response_model=InvestmentMasterResponse,
)
def create(
    data: InvestmentMasterCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return InvestmentMasterService.create(
        db,
        data,
        user_id,
    )


@router.put(
    "/{investment_id}",
    response_model=InvestmentMasterResponse,
)
def update(
    investment_id: UUID,
    data: InvestmentMasterUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
    is_admin: bool = Depends(get_is_admin),
):
    """Own investments - shared ones by an admin only."""
    investment = InvestmentMasterService.update(
        db,
        investment_id,
        data,
        user_id,
        is_admin,
    )
    if not investment:
        raise HTTPException(
            status_code=404,
            detail="Investment not found",
        )
    return investment


@router.delete("/{investment_id}")
def delete(
    investment_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
    is_admin: bool = Depends(get_is_admin),
):
    """
    Own investments - shared ones by an admin only. Refused (400) while
    holdings / transactions use it.
    """
    success = InvestmentMasterService.delete(
        db,
        investment_id,
        user_id,
        is_admin,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail="Investment not found",
        )
    return {
        "message": "Investment deleted successfully"
    }