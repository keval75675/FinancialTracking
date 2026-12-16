from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.constants.provident_fund import MAX_FINANCIAL_YEAR, MIN_FINANCIAL_YEAR
from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.provident_fund import (
    ProvidentFundCalculateRequest,
    ProvidentFundCalculateResponse,
    ProvidentFundCreate,
    ProvidentFundEntryCreate,
    ProvidentFundEntryResponse,
    ProvidentFundEntryUpdate,
    ProvidentFundInterestUpdate,
    ProvidentFundRateCreate,
    ProvidentFundRateResponse,
    ProvidentFundRateUpdate,
    ProvidentFundResponse,
    ProvidentFundStatementResponse,
    ProvidentFundStatusUpdate,
    ProvidentFundSummaryResponse,
    ProvidentFundUpdate,
)
from app.services.provident_fund_entry_service import ProvidentFundEntryService
from app.services.provident_fund_rate_service import ProvidentFundRateService
from app.services.provident_fund_service import ProvidentFundService

router = APIRouter()

FinancialYear = Path(
    ...,
    ge=MIN_FINANCIAL_YEAR,
    le=MAX_FINANCIAL_YEAR,
    description="Financial year by its starting year (2024 = FY 2024-25)",
)


# -----------------------------
# Database Session
# -----------------------------
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_fund_or_404(db: Session, fund_id, user_id):
    fund = ProvidentFundService.get_by_id(db, fund_id, user_id)
    if not fund:
        raise HTTPException(
            status_code=404,
            detail="Provident fund not found",
        )
    return fund


# -----------------------------
# Get Provident Funds
# -----------------------------
@router.get(
    "",
    response_model=list[ProvidentFundResponse],
)
def get_provident_funds(
    scheme_type: Optional[str] = None,
    status: Optional[str] = None,
    account_id: Optional[UUID] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Active first, then inactive, then closed - with balance, interest and warnings."""
    return ProvidentFundService.get_all(
        db=db,
        user_id=user_id,
        scheme_type=scheme_type,
        status=status,
        account_id=account_id,
        search=search,
    )


# -----------------------------
# Summary
# -----------------------------
@router.get(
    "/summary",
    response_model=ProvidentFundSummaryResponse,
)
def get_summary(
    scheme_type: Optional[str] = None,
    account_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return ProvidentFundService.get_summary(
        db,
        user_id,
        scheme_type=scheme_type,
        account_id=account_id,
    )


# -----------------------------
# Calculate (projection, nothing saved)
# -----------------------------
@router.post(
    "/calculate",
    response_model=ProvidentFundCalculateResponse,
)
def calculate(
    data: ProvidentFundCalculateRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return ProvidentFundService.calculate(db, data, user_id)


# -----------------------------
# Interest rates
# -----------------------------
@router.get(
    "/interest-rates",
    response_model=list[ProvidentFundRateResponse],
)
def get_interest_rates(
    scheme_type: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Rates in force for the user (own rates replace official ones), newest first."""
    return ProvidentFundRateService.get_all(db, user_id, scheme_type)


@router.post(
    "/interest-rates",
    response_model=ProvidentFundRateResponse,
)
def create_interest_rate(
    data: ProvidentFundRateCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return ProvidentFundRateService.create(db, data, user_id)


@router.put(
    "/interest-rates/{rate_id}",
    response_model=ProvidentFundRateResponse,
)
def update_interest_rate(
    rate_id: UUID,
    data: ProvidentFundRateUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    rate = ProvidentFundRateService.update(db, rate_id, data, user_id)
    if not rate:
        raise HTTPException(status_code=404, detail="Interest rate not found")
    return rate


@router.delete("/interest-rates/{rate_id}")
def delete_interest_rate(
    rate_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    if not ProvidentFundRateService.delete(db, rate_id, user_id):
        raise HTTPException(status_code=404, detail="Interest rate not found")
    return {"message": "Interest rate deleted successfully"}


# -----------------------------
# Get Provident Fund By Id
# -----------------------------
@router.get(
    "/{fund_id}",
    response_model=ProvidentFundResponse,
)
def get_provident_fund(
    fund_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    item = ProvidentFundService.get_mapped(db, fund_id, user_id)
    if not item:
        raise HTTPException(status_code=404, detail="Provident fund not found")
    return item


# -----------------------------
# Statement (year-wise passbook)
# -----------------------------
@router.get(
    "/{fund_id}/statement",
    response_model=ProvidentFundStatementResponse,
)
def get_statement(
    fund_id: UUID,
    financial_year: Optional[int] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Opening balance, contributions, withdrawals, interest (credited /
    calculated / accrued) and closing balance per financial year, with the
    monthly interest. financial_year = one year only.
    """
    statement = ProvidentFundService.get_statement(db, fund_id, user_id, financial_year)
    if not statement:
        raise HTTPException(status_code=404, detail="Provident fund not found")
    return statement


# -----------------------------
# Create Provident Fund
# -----------------------------
@router.post(
    "",
    response_model=ProvidentFundResponse,
)
def create_provident_fund(
    data: ProvidentFundCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return ProvidentFundService.create(db, data, user_id)


# -----------------------------
# Update Provident Fund
# -----------------------------
@router.put(
    "/{fund_id}",
    response_model=ProvidentFundResponse,
)
def update_provident_fund(
    fund_id: UUID,
    data: ProvidentFundUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    item = ProvidentFundService.update(db, fund_id, data, user_id)
    if not item:
        raise HTTPException(status_code=404, detail="Provident fund not found")
    return item


# -----------------------------
# Update Status (active / inactive / closed)
# -----------------------------
@router.put(
    "/{fund_id}/status",
    response_model=ProvidentFundResponse,
)
def update_provident_fund_status(
    fund_id: UUID,
    data: ProvidentFundStatusUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    item = ProvidentFundService.update_status(db, fund_id, data, user_id)
    if not item:
        raise HTTPException(status_code=404, detail="Provident fund not found")
    return item


# -----------------------------
# Delete Provident Fund
# -----------------------------
@router.delete("/{fund_id}")
def delete_provident_fund(
    fund_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    if not ProvidentFundService.delete(db, fund_id, user_id):
        raise HTTPException(status_code=404, detail="Provident fund not found")
    return {"message": "Provident fund deleted successfully"}


# -----------------------------
# Entries (passbook)
# -----------------------------
@router.get(
    "/{fund_id}/entries",
    response_model=list[ProvidentFundEntryResponse],
)
def get_entries(
    fund_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Oldest first, with the balance after every entry."""
    fund = get_fund_or_404(db, fund_id, user_id)
    return ProvidentFundEntryService.get_all(db, fund)


@router.post(
    "/{fund_id}/entries",
    response_model=ProvidentFundEntryResponse,
)
def create_entry(
    fund_id: UUID,
    data: ProvidentFundEntryCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    fund = get_fund_or_404(db, fund_id, user_id)
    return ProvidentFundEntryService.create(db, fund, data, user_id)


@router.put(
    "/{fund_id}/entries/{entry_id}",
    response_model=ProvidentFundEntryResponse,
)
def update_entry(
    fund_id: UUID,
    entry_id: UUID,
    data: ProvidentFundEntryUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    fund = get_fund_or_404(db, fund_id, user_id)
    entry = ProvidentFundEntryService.update(db, fund, entry_id, data, user_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@router.delete("/{fund_id}/entries/{entry_id}")
def delete_entry(
    fund_id: UUID,
    entry_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    fund = get_fund_or_404(db, fund_id, user_id)
    if not ProvidentFundEntryService.delete(db, fund, entry_id):
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"message": "Entry deleted successfully"}


# -----------------------------
# Interest of a financial year (edit / back to calculated)
# -----------------------------
@router.put(
    "/{fund_id}/interest/{financial_year}",
    response_model=ProvidentFundEntryResponse,
)
def set_interest(
    data: ProvidentFundInterestUpdate,
    fund_id: UUID,
    financial_year: int = FinancialYear,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Credited / edited interest of the year - replaces the calculated interest."""
    fund = get_fund_or_404(db, fund_id, user_id)
    return ProvidentFundEntryService.set_interest(db, fund, financial_year, data, user_id)


@router.delete("/{fund_id}/interest/{financial_year}")
def reset_interest(
    fund_id: UUID,
    financial_year: int = FinancialYear,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Back to the calculated interest of the year."""
    fund = get_fund_or_404(db, fund_id, user_id)
    if not ProvidentFundEntryService.reset_interest(db, fund, financial_year):
        raise HTTPException(status_code=404, detail="No interest recorded for this financial year")
    return {"message": "Interest reset to the calculated interest"}
