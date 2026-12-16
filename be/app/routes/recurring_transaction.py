from datetime import date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.recurring_transaction import (
    RecurringCalendarResponse,
    RecurringProcessResponse,
    RecurringSchedulePreviewRequest,
    RecurringSchedulePreviewResponse,
    RecurringTransactionCreate,
    RecurringTransactionResponse,
    RecurringTransactionStatusUpdate,
    RecurringTransactionUpdate,
)
from app.services.recurring_calendar_service import (
    RecurringCalendarService,
)
from app.services.recurring_transaction_posting_service import (
    RecurringTransactionPostingService,
)
from app.services.recurring_transaction_service import (
    RecurringTransactionService,
)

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


# -----------------------------
# Get Recurring Transactions
# -----------------------------
@router.get(
    "",
    response_model=list[RecurringTransactionResponse],
)
def get_recurring_transactions(
    status: Optional[str] = None,
    frequency: Optional[str] = None,
    account_id: Optional[int] = None,
    type_id: Optional[int] = None,
    category_id: Optional[int] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return RecurringTransactionService.get_all(
        db=db,
        user_id=user_id,
        status=status,
        frequency=frequency,
        account_id=account_id,
        type_id=type_id,
        category_id=category_id,
        search=search,
    )


# -----------------------------
# Calendar (posted + upcoming occurrences)
# -----------------------------
@router.get(
    "/calendar",
    response_model=RecurringCalendarResponse,
)
def get_calendar(
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return RecurringCalendarService.get_calendar(
        db,
        user_id,
        start_date,
        end_date,
    )


# -----------------------------
# Preview schedule (nothing saved)
# -----------------------------
@router.post(
    "/preview",
    response_model=RecurringSchedulePreviewResponse,
)
def preview_schedule(
    data: RecurringSchedulePreviewRequest,
    user_id: int = Depends(get_current_user),
):
    return RecurringTransactionService.preview(data)


# -----------------------------
# Post due occurrences now
# -----------------------------
@router.post(
    "/process",
    response_model=RecurringProcessResponse,
)
def process_recurring_transactions(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Posts every due occurrence (up to today) of the user's active
    recurring transactions into transactions. The background scheduler
    does the same for all users; this lets the app post immediately
    (e.g. right after a recurring transaction is saved).
    """
    return RecurringTransactionPostingService.process_due(
        db,
        user_id=user_id,
    )


# -----------------------------
# Get Recurring Transaction By Id
# -----------------------------
@router.get(
    "/{recurring_id}",
    response_model=RecurringTransactionResponse,
)
def get_recurring_transaction(
    recurring_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    item = RecurringTransactionService.get_by_id(
        db,
        recurring_id,
        user_id,
    )
    if not item:
        raise HTTPException(
            status_code=404,
            detail="Recurring transaction not found",
        )

    return RecurringTransactionService.map_recurring_transaction(item)


# -----------------------------
# Create Recurring Transaction
# -----------------------------
@router.post(
    "",
    response_model=RecurringTransactionResponse,
)
def create_recurring_transaction(
    data: RecurringTransactionCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return RecurringTransactionService.create(
        db,
        data,
        user_id,
    )


# -----------------------------
# Update Recurring Transaction
# -----------------------------
@router.put(
    "/{recurring_id}",
    response_model=RecurringTransactionResponse,
)
def update_recurring_transaction(
    recurring_id: UUID,
    data: RecurringTransactionUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    item = RecurringTransactionService.update(
        db,
        recurring_id,
        data,
        user_id,
    )
    if not item:
        raise HTTPException(
            status_code=404,
            detail="Recurring transaction not found",
        )
    return item


# -----------------------------
# Update Status (pause / resume)
# -----------------------------
@router.put(
    "/{recurring_id}/status",
    response_model=RecurringTransactionResponse,
)
def update_recurring_transaction_status(
    recurring_id: UUID,
    data: RecurringTransactionStatusUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    item = RecurringTransactionService.update_status(
        db,
        recurring_id,
        data,
        user_id,
    )
    if not item:
        raise HTTPException(
            status_code=404,
            detail="Recurring transaction not found",
        )
    return item


# -----------------------------
# Delete Recurring Transaction
# -----------------------------
@router.delete("/{recurring_id}")
def delete_recurring_transaction(
    recurring_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    success = RecurringTransactionService.delete(
        db,
        recurring_id,
        user_id,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail="Recurring transaction not found",
        )

    return {
        "message": "Recurring transaction deleted successfully"
    }
