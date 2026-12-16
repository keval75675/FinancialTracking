from datetime import date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.constants.budget import (
    DEFAULT_HISTORY_COUNT,
    DEFAULT_SUGGESTION_MONTHS,
    MAX_HISTORY_COUNT,
    MAX_SUGGESTION_MONTHS,
    BudgetPeriodType,
)
from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.budget import (
    BudgetCreate,
    BudgetHistoryResponse,
    BudgetReportResponse,
    BudgetResponse,
    BudgetStatusUpdate,
    BudgetSuggestionResponse,
    BudgetUpdate,
)
from app.services.budget_report_service import BudgetReportService
from app.services.budget_service import BudgetService

router = APIRouter()


# -----------------------------
# Database Session
# -----------------------------
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_budget_or_404(db: Session, budget_id, user_id):
    budget = BudgetService.get_by_id(db, budget_id, user_id)
    if not budget:
        raise HTTPException(
            status_code=404,
            detail="Budget not found",
        )
    return budget


# -----------------------------
# Get Budgets
# -----------------------------
@router.get(
    "",
    response_model=list[BudgetResponse],
)
def get_budgets(
    status: Optional[str] = None,
    period_type: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return BudgetService.get_all(
        db=db,
        user_id=user_id,
        status=status,
        period_type=period_type,
        search=search,
    )


# -----------------------------
# Suggestions (average past spending, nothing saved)
# -----------------------------
@router.get(
    "/suggestions",
    response_model=BudgetSuggestionResponse,
)
def get_suggestions(
    months: int = Query(DEFAULT_SUGGESTION_MONTHS, ge=1, le=MAX_SUGGESTION_MONTHS),
    period_type: str = BudgetPeriodType.MONTHLY,
    as_of: Optional[date] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Average spending per category / sub category over the last `months`
    complete months, scaled to one `period_type` period. Used to pre-fill
    the planned amounts of a new budget.
    """
    return BudgetReportService.get_suggestions(
        db,
        user_id,
        months,
        period_type,
        as_of,
    )


# -----------------------------
# Get Budget By Id
# -----------------------------
@router.get(
    "/{budget_id}",
    response_model=BudgetResponse,
)
def get_budget(
    budget_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    budget = get_budget_or_404(db, budget_id, user_id)
    return BudgetService.map_budget(db, budget)


# -----------------------------
# Budget vs Actual (one period)
# -----------------------------
@router.get(
    "/{budget_id}/report",
    response_model=BudgetReportResponse,
)
def get_budget_report(
    budget_id: UUID,
    as_of: Optional[date] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Budget vs actual of the period containing `as_of` (default: the
    current period, or the first / last period when the budget has not
    started / has ended).
    """
    budget = get_budget_or_404(db, budget_id, user_id)
    return BudgetReportService.get_report(db, budget, as_of)


# -----------------------------
# History (totals of the last N periods)
# -----------------------------
@router.get(
    "/{budget_id}/history",
    response_model=BudgetHistoryResponse,
)
def get_budget_history(
    budget_id: UUID,
    count: int = Query(DEFAULT_HISTORY_COUNT, ge=1, le=MAX_HISTORY_COUNT),
    as_of: Optional[date] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    budget = get_budget_or_404(db, budget_id, user_id)
    return BudgetReportService.get_history(db, budget, count, as_of)


# -----------------------------
# Create Budget
# -----------------------------
@router.post(
    "",
    response_model=BudgetResponse,
)
def create_budget(
    data: BudgetCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return BudgetService.create(
        db,
        data,
        user_id,
    )


# -----------------------------
# Update Budget
# -----------------------------
@router.put(
    "/{budget_id}",
    response_model=BudgetResponse,
)
def update_budget(
    budget_id: UUID,
    data: BudgetUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    budget = BudgetService.update(
        db,
        budget_id,
        data,
        user_id,
    )
    if not budget:
        raise HTTPException(
            status_code=404,
            detail="Budget not found",
        )
    return budget


# -----------------------------
# Update Status (archive / restore)
# -----------------------------
@router.put(
    "/{budget_id}/status",
    response_model=BudgetResponse,
)
def update_budget_status(
    budget_id: UUID,
    data: BudgetStatusUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    budget = BudgetService.update_status(
        db,
        budget_id,
        data,
        user_id,
    )
    if not budget:
        raise HTTPException(
            status_code=404,
            detail="Budget not found",
        )
    return budget


# -----------------------------
# Delete Budget
# -----------------------------
@router.delete("/{budget_id}")
def delete_budget(
    budget_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    success = BudgetService.delete(
        db,
        budget_id,
        user_id,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail="Budget not found",
        )

    return {
        "message": "Budget deleted successfully"
    }
