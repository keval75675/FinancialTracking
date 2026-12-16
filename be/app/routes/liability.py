from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.liability import (
    EmiImportMatchRequest,
    EmiImportMatchResponse,
    LiabilityAutoPayCreate,
    LiabilityAutoPayUpdate,
    LiabilityCalculateRequest,
    LiabilityCalculateResponse,
    LiabilityCreate,
    LiabilityPaymentCreate,
    LiabilityPaymentResponse,
    LiabilityPaymentUpdate,
    LiabilityRateChangeCreate,
    LiabilityRateChangePreviewResponse,
    LiabilityRateChangeResponse,
    LiabilityRateChangeUpdate,
    LiabilityRecordDueRequest,
    LiabilityRecordDueResponse,
    LiabilityResponse,
    LiabilityScheduleResponse,
    LiabilityStatusUpdate,
    LiabilitySummaryResponse,
    LiabilityUpdate,
)
from app.services.liability_auto_pay_service import (
    EmiImportMatcher,
    LiabilityAutoPayService,
)
from app.services.liability_payment_service import LiabilityPaymentService
from app.services.liability_rate_change_service import LiabilityRateChangeService
from app.services.liability_service import LiabilityService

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


def get_liability_or_404(db: Session, liability_id, user_id):
    liability = LiabilityService.get_by_id(db, liability_id, user_id)
    if not liability:
        raise HTTPException(
            status_code=404,
            detail="Liability not found",
        )
    return liability


# -----------------------------
# Get Liabilities
# -----------------------------
@router.get(
    "",
    response_model=list[LiabilityResponse],
)
def get_liabilities(
    status: Optional[str] = None,
    liability_type: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return LiabilityService.get_all(
        db=db,
        user_id=user_id,
        status=status,
        liability_type=liability_type,
        search=search,
    )


# -----------------------------
# Summary
# -----------------------------
@router.get(
    "/summary",
    response_model=LiabilitySummaryResponse,
)
def get_summary(
    liability_type: Optional[str] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return LiabilityService.get_summary(
        db,
        user_id,
        liability_type,
    )


# -----------------------------
# EMI Calculator (preview, nothing saved)
# -----------------------------
@router.post(
    "/calculate",
    response_model=LiabilityCalculateResponse,
)
def calculate(
    data: LiabilityCalculateRequest,
    user_id: int = Depends(get_current_user),
):
    return LiabilityService.calculate(data)


# -----------------------------
# Bank Statement Import - EMIs already recorded (nothing saved)
# -----------------------------
@router.post(
    "/import-matches",
    response_model=EmiImportMatchResponse,
)
def get_import_matches(
    data: EmiImportMatchRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Rows of a bank statement that are EMIs already recorded - posted by
    the EMI auto-pay or linked to a loan payment - so the import preview
    can skip them. POST /transactions/save skips them as well.
    """
    return EmiImportMatcher.match_rows(
        db,
        user_id,
        data.account_id,
        data.rows,
    )


# -----------------------------
# Get Liability By Id
# -----------------------------
@router.get(
    "/{liability_id}",
    response_model=LiabilityResponse,
)
def get_liability(
    liability_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    return LiabilityService.map_liability(liability)


# -----------------------------
# Remaining Repayment Schedule
# -----------------------------
@router.get(
    "/{liability_id}/schedule",
    response_model=LiabilityScheduleResponse,
)
def get_schedule(
    liability_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Instalments left to repay the outstanding principal at the current
    EMI (reflects prepayments - the tenure gets shorter).
    """
    liability = get_liability_or_404(db, liability_id, user_id)
    return LiabilityService.get_schedule(liability)


# -----------------------------
# Create Liability
# -----------------------------
@router.post(
    "",
    response_model=LiabilityResponse,
)
def create_liability(
    data: LiabilityCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    return LiabilityService.create(
        db,
        data,
        user_id,
    )


# -----------------------------
# Update Liability
# -----------------------------
@router.put(
    "/{liability_id}",
    response_model=LiabilityResponse,
)
def update_liability(
    liability_id: UUID,
    data: LiabilityUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = LiabilityService.update(
        db,
        liability_id,
        data,
        user_id,
    )
    if not liability:
        raise HTTPException(
            status_code=404,
            detail="Liability not found",
        )
    return liability


# -----------------------------
# Update Status (close / reopen)
# -----------------------------
@router.put(
    "/{liability_id}/status",
    response_model=LiabilityResponse,
)
def update_liability_status(
    liability_id: UUID,
    data: LiabilityStatusUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = LiabilityService.update_status(
        db,
        liability_id,
        data,
        user_id,
    )
    if not liability:
        raise HTTPException(
            status_code=404,
            detail="Liability not found",
        )
    return liability


# -----------------------------
# Delete Liability
# -----------------------------
@router.delete("/{liability_id}")
def delete_liability(
    liability_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    success = LiabilityService.delete(
        db,
        liability_id,
        user_id,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail="Liability not found",
        )

    return {
        "message": "Liability deleted successfully"
    }


# -----------------------------
# Get Payments
# -----------------------------
@router.get(
    "/{liability_id}/payments",
    response_model=list[LiabilityPaymentResponse],
)
def get_payments(
    liability_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    return LiabilityPaymentService.get_all(db, liability)


# -----------------------------
# Record Due EMIs
# -----------------------------
@router.post(
    "/{liability_id}/payments/record-due",
    response_model=LiabilityRecordDueResponse,
)
def record_due_emis(
    liability_id: UUID,
    data: Optional[LiabilityRecordDueRequest] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Adds an EMI payment for every unpaid instalment due up to `up_to`
    (default today) - catches up an existing loan in one go, or marks
    this month's EMI as paid.
    """
    liability = get_liability_or_404(db, liability_id, user_id)
    return LiabilityPaymentService.record_due(
        db,
        liability,
        data or LiabilityRecordDueRequest(),
        user_id,
    )


# -----------------------------
# Create Payment
# -----------------------------
@router.post(
    "/{liability_id}/payments",
    response_model=LiabilityPaymentResponse,
)
def create_payment(
    liability_id: UUID,
    data: LiabilityPaymentCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    return LiabilityPaymentService.create(
        db,
        liability,
        data,
        user_id,
    )


# -----------------------------
# Update Payment
# -----------------------------
@router.put(
    "/{liability_id}/payments/{payment_id}",
    response_model=LiabilityPaymentResponse,
)
def update_payment(
    liability_id: UUID,
    payment_id: UUID,
    data: LiabilityPaymentUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    payment = LiabilityPaymentService.update(
        db,
        liability,
        payment_id,
        data,
        user_id,
    )
    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found",
        )
    return payment


# -----------------------------
# Delete Payment
# -----------------------------
@router.delete("/{liability_id}/payments/{payment_id}")
def delete_payment(
    liability_id: UUID,
    payment_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    success = LiabilityPaymentService.delete(
        db,
        liability,
        payment_id,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail="Payment not found",
        )

    return {
        "message": "Payment deleted successfully"
    }


# -----------------------------
# Get Rate Changes (floating rate)
# -----------------------------
@router.get(
    "/{liability_id}/rate-changes",
    response_model=list[LiabilityRateChangeResponse],
)
def get_rate_changes(
    liability_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    return LiabilityRateChangeService.get_all(liability)


# -----------------------------
# Preview Rate Change (nothing saved)
# -----------------------------
@router.post(
    "/{liability_id}/rate-changes/preview",
    response_model=LiabilityRateChangePreviewResponse,
)
def preview_rate_change(
    liability_id: UUID,
    data: LiabilityRateChangeCreate,
    change_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    EMI, remaining EMIs and interest from the effective date on - at the
    old rate vs the new rate. `change_id`: the rate change being edited.
    """
    liability = get_liability_or_404(db, liability_id, user_id)
    change = None
    if change_id:
        change = LiabilityRateChangeService.get_by_id(db, liability, change_id)
        if not change:
            raise HTTPException(
                status_code=404,
                detail="Rate change not found",
            )
    return LiabilityRateChangeService.preview(liability, data, change)


# -----------------------------
# Create Rate Change
# -----------------------------
@router.post(
    "/{liability_id}/rate-changes",
    response_model=LiabilityRateChangeResponse,
)
def create_rate_change(
    liability_id: UUID,
    data: LiabilityRateChangeCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    return LiabilityRateChangeService.create(
        db,
        liability,
        data,
        user_id,
    )


# -----------------------------
# Update Rate Change
# -----------------------------
@router.put(
    "/{liability_id}/rate-changes/{change_id}",
    response_model=LiabilityRateChangeResponse,
)
def update_rate_change(
    liability_id: UUID,
    change_id: UUID,
    data: LiabilityRateChangeUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    change = LiabilityRateChangeService.update(
        db,
        liability,
        change_id,
        data,
    )
    if not change:
        raise HTTPException(
            status_code=404,
            detail="Rate change not found",
        )
    return change


# -----------------------------
# Delete Rate Change
# -----------------------------
@router.delete("/{liability_id}/rate-changes/{change_id}")
def delete_rate_change(
    liability_id: UUID,
    change_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    success = LiabilityRateChangeService.delete(
        db,
        liability,
        change_id,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail="Rate change not found",
        )

    return {
        "message": "Rate change deleted successfully"
    }


# -----------------------------
# EMI Auto-pay (recurring transaction posting the EMIs)
# -----------------------------
@router.post(
    "/{liability_id}/auto-pay",
    response_model=LiabilityResponse,
)
def create_auto_pay(
    liability_id: UUID,
    data: LiabilityAutoPayCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Turns on the EMI auto-pay: a monthly recurring transaction on the EMI
    day. The recurring transaction job posts the EMI in force on every
    due date into `transactions` and records the loan payment with it.
    """
    liability = get_liability_or_404(db, liability_id, user_id)
    return LiabilityAutoPayService.create(
        db,
        liability,
        data,
        user_id,
    )


@router.put(
    "/{liability_id}/auto-pay",
    response_model=LiabilityResponse,
)
def update_auto_pay(
    liability_id: UUID,
    data: LiabilityAutoPayUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    liability = get_liability_or_404(db, liability_id, user_id)
    result = LiabilityAutoPayService.update(
        db,
        liability,
        data,
        user_id,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Auto-pay is not on for this liability",
        )
    return result


@router.delete("/{liability_id}/auto-pay")
def delete_auto_pay(
    liability_id: UUID,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """Turns the auto-pay off - posted transactions and payments are kept."""
    liability = get_liability_or_404(db, liability_id, user_id)
    if not LiabilityAutoPayService.delete(db, liability):
        raise HTTPException(
            status_code=404,
            detail="Auto-pay is not on for this liability",
        )

    return {
        "message": "Auto-pay turned off"
    }
