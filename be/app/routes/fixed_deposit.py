from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.fixed_deposit import (
    FixedDepositCalculateRequest,
    FixedDepositCalculateResponse,
    FixedDepositCreate,
    FixedDepositResponse,
    FixedDepositStatusUpdate,
    FixedDepositSummaryResponse,
    FixedDepositUpdate,
)
from app.services.fixed_deposit_service import (
    FixedDepositService,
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
# Get Fixed Deposits
# -----------------------------
@router.get(
    "",
    response_model=list[FixedDepositResponse],
)
def get_fixed_deposits(
    account_id: Optional[UUID] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return FixedDepositService.get_all(
        db=db,
        user_id=user_id,
        account_id=account_id,
        status=status,
        search=search,
    )


# -----------------------------
# Summary
# -----------------------------
@router.get(
    "/summary",
    response_model=FixedDepositSummaryResponse,
)
def get_summary(
    account_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return FixedDepositService.get_summary(
        db,
        user_id,
        account_id,
    )


# -----------------------------
# Calculate (preview, nothing saved)
# -----------------------------
@router.post(
    "/calculate",
    response_model=FixedDepositCalculateResponse,
)
def calculate(
    data: FixedDepositCalculateRequest,
    user_id: int = Depends(get_current_user),
):
    return FixedDepositService.calculate(data)


# -----------------------------
# Get Fixed Deposit By Id
# -----------------------------
@router.get(
    "/{fd_id}",
    response_model=FixedDepositResponse,
)
def get_fixed_deposit(
    fd_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    fd = FixedDepositService.get_by_id(
        db,
        fd_id,
        user_id,
    )
    if not fd:
        raise HTTPException(
            status_code=404,
            detail="Fixed deposit not found",
        )

    return FixedDepositService.map_fixed_deposit(fd)


# -----------------------------
# Create Fixed Deposit
# -----------------------------
@router.post(
    "",
    response_model=FixedDepositResponse,
)
def create_fixed_deposit(
    data: FixedDepositCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return FixedDepositService.create(
        db,
        data,
        user_id,
    )


# -----------------------------
# Update Fixed Deposit
# -----------------------------
@router.put(
    "/{fd_id}",
    response_model=FixedDepositResponse,
)
def update_fixed_deposit(
    fd_id: UUID,
    data: FixedDepositUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    fd = FixedDepositService.update(
        db,
        fd_id,
        data,
        user_id,
    )
    if not fd:
        raise HTTPException(
            status_code=404,
            detail="Fixed deposit not found",
        )
    return fd


# -----------------------------
# Update Status (mature / close / renew)
# -----------------------------
@router.put(
    "/{fd_id}/status",
    response_model=FixedDepositResponse,
)
def update_fixed_deposit_status(
    fd_id: UUID,
    data: FixedDepositStatusUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    fd = FixedDepositService.update_status(
        db,
        fd_id,
        data,
        user_id,
    )
    if not fd:
        raise HTTPException(
            status_code=404,
            detail="Fixed deposit not found",
        )
    return fd


# -----------------------------
# Delete Fixed Deposit
# -----------------------------
@router.delete("/{fd_id}")
def delete_fixed_deposit(
    fd_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    success = FixedDepositService.delete(
        db,
        fd_id,
        user_id,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail="Fixed deposit not found",
        )

    return {
        "message": "Fixed deposit deleted successfully"
    }
