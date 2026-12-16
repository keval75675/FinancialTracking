from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from uuid import UUID
from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.investment_account import (
    InvestmentAccountCreate,
    InvestmentAccountUpdate,
    InvestmentAccountResponse,
)
from app.services.investment_account_service import (
    InvestmentAccountService,
)

router = APIRouter()
# DB SESSION
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.get(
    "",
    response_model=list[InvestmentAccountResponse],
)
def get_accounts(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    return InvestmentAccountService.get_all(
        db,
        user_id,
    )

@router.get(
    "/{account_id}",
    response_model=InvestmentAccountResponse,
)
def get_account(
    account_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    account = InvestmentAccountService.get_by_id(
        db,
        account_id,
        user_id,
    )

    if not account:
        raise HTTPException(
            status_code=404,
            detail="Account not found",
        )

    return account

@router.post(
    "",
    response_model=InvestmentAccountResponse,
)
def create_account(
    data: InvestmentAccountCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    return InvestmentAccountService.create(
        db,
        data,
        user_id,
    )

@router.put(
    "/{account_id}",
    response_model=InvestmentAccountResponse,
)
def update_account(
    account_id: UUID,
    data: InvestmentAccountUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    account = InvestmentAccountService.update(
        db,
        account_id,
        data,
        user_id,
    )

    if not account:
        raise HTTPException(
            status_code=404,
            detail="Account not found",
        )

    return account

@router.delete("/{account_id}")
def delete_account(
    account_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    success = InvestmentAccountService.delete(
        db,
        account_id,
        user_id,
    )

    if not success:
        raise HTTPException(
            status_code=404,
            detail="Account not found",
        )

    return {
        "message": "Investment account deleted successfully"
    }