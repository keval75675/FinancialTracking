from typing import Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.investment_holding import (
    InvestmentHoldingCreate,
    InvestmentHoldingListResponse,
    InvestmentHoldingUpdate,
    InvestmentHoldingResponse,
)

from app.schemas.investment_holding_transaction import (
    InvestmentHoldingTransactionCreate,
    InvestmentHoldingTransactionDeleteResponse,
    InvestmentHoldingTransactionResponse,
    InvestmentHoldingTransactionResult,
    InvestmentHoldingTransactionUpdate,
)

from app.services.investment_holding_service import (
    InvestmentHoldingService,
)
from app.services.investment_holding_transaction_service import (
    InvestmentHoldingTransactionService,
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


def get_holding_or_404(db: Session, holding_id, user_id):
    holding = InvestmentHoldingService.get_by_id(db, holding_id, user_id)
    if not holding:
        raise HTTPException(
            status_code=404,
            detail="Holding not found",
        )
    return holding


# -----------------------------
# Get Holdings
# -----------------------------
@router.get(
    "",
    response_model=list[InvestmentHoldingListResponse],
)
def get_holdings(
    account_id: Optional[UUID] = None,
    investment_type: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return InvestmentHoldingService.get_all(
        db=db,
        user_id=user_id,
        account_id=account_id,
        investment_type=investment_type,
        search=search,
    )


# -----------------------------
# Get Holding By Id
# -----------------------------
@router.get(
    "/{holding_id}",
    response_model=InvestmentHoldingResponse,
)
def get_holding(
    holding_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    # valued as listed (MF / STOCK: price of the investment master)
    holding = InvestmentHoldingService.get_mapped(
        db,
        holding_id,
        user_id,
    )
    if not holding:
        raise HTTPException(
            status_code=404,
            detail="Holding not found",
        )

    return holding


# -----------------------------
# Create Holding
# -----------------------------
@router.post(
    "",
    response_model=InvestmentHoldingResponse,
)
def create_holding(
    data: InvestmentHoldingCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return InvestmentHoldingService.create(
        db,
        data,
        user_id,
    )


# -----------------------------
# Update Holding
# -----------------------------
@router.put(
    "/{holding_id}",
    response_model=InvestmentHoldingResponse,
)
def update_holding(
    holding_id: UUID,
    data: InvestmentHoldingUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    holding = InvestmentHoldingService.update(
        db,
        holding_id,
        data,
        user_id,
    )
    if not holding:
        raise HTTPException(
            status_code=404,
            detail="Holding not found",
        )
    return holding


# -----------------------------
# Delete Holding
# -----------------------------
@router.delete("/{holding_id}")
def delete_holding(
    holding_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    success = InvestmentHoldingService.delete(
        db,
        holding_id,
        user_id,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail="Holding not found",
        )

    return {
        "message": "Holding deleted successfully"
    }

# -----------------------------
# Payments of a holding
# (BUY / SELL: gold, NPS - DEPOSIT / WITHDRAWAL: SSY, NSC ...)
# -----------------------------
@router.get(
    "/{holding_id}/transactions",
    response_model=list[InvestmentHoldingTransactionResponse],
)
def get_transactions(
    holding_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Manual payments of the holding, newest first."""
    holding = get_holding_or_404(db, holding_id, user_id)
    return InvestmentHoldingTransactionService.get_all(db, holding)


@router.post(
    "/{holding_id}/transactions",
    response_model=InvestmentHoldingTransactionResult,
)
def create_transaction(
    holding_id: UUID,
    data: InvestmentHoldingTransactionCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Records the payment and updates the holding - returns both."""
    holding = get_holding_or_404(db, holding_id, user_id)
    return InvestmentHoldingTransactionService.create(
        db,
        holding,
        data,
        user_id,
    )


@router.put(
    "/{holding_id}/transactions/{transaction_id}",
    response_model=InvestmentHoldingTransactionResult,
)
def update_transaction(
    holding_id: UUID,
    transaction_id: UUID,
    data: InvestmentHoldingTransactionUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    holding = get_holding_or_404(db, holding_id, user_id)
    item = InvestmentHoldingTransactionService.update(
        db,
        holding,
        transaction_id,
        data,
        user_id,
    )
    if not item:
        raise HTTPException(
            status_code=404,
            detail="Payment not found",
        )
    return item


@router.delete(
    "/{holding_id}/transactions/{transaction_id}",
    response_model=InvestmentHoldingTransactionDeleteResponse,
)
def delete_transaction(
    holding_id: UUID,
    transaction_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Removes the payment and takes it out of the holding."""
    holding = get_holding_or_404(db, holding_id, user_id)
    result = InvestmentHoldingTransactionService.delete(
        db,
        holding,
        transaction_id,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Payment not found",
        )
    return {
        "message": "Payment deleted successfully",
        "holding": result,
    }