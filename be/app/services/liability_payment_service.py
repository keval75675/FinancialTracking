from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.constants.liability import (
    MAX_TENURE_MONTHS,
    LiabilityPaymentType,
    LiabilityStatus,
)
from app.models.liability import Liability, LiabilityPayment
from app.models.models import Transaction
from app.schemas.liability import (
    LiabilityPaymentCreate,
    LiabilityPaymentUpdate,
    LiabilityRecordDueRequest,
)
from app.services.liability_service import LiabilityService
from app.utils.liability_calculator import (
    ZERO,
    count_due,
    due_date,
    money,
)


class LiabilityPaymentService:
    """
    Repayments of a liability. Every payment is split into principal /
    interest / charges by walking all payments of the liability in date
    order (see apply_payments), so the outstanding principal stays right
    when a payment is back-dated, edited or deleted.
    """

    # -----------------------------
    # Mapping / derived values
    # -----------------------------
    @staticmethod
    def map_payment(payment: LiabilityPayment, row: dict):
        txn = payment.transaction
        return {
            "id": payment.id,
            "liability_id": payment.liability_id,
            "payment_date": payment.payment_date,
            "payment_type": payment.payment_type,
            "amount": payment.amount,
            "principal_component": payment.principal_component,
            "interest_component": payment.interest_component,
            "transaction_id": payment.transaction_id,
            "remarks": payment.remarks,
            "user_id": payment.user_id,
            "created_at": payment.created_at,
            "updated_at": payment.updated_at,
            "principal_paid": row["principal_paid"],
            "interest_paid": row["interest_paid"],
            "charges_paid": row["charges_paid"],
            "outstanding_after": row["outstanding_after"],
            "interest_rate": row["interest_rate"],
            "is_auto_split": row["is_auto_split"],
            # posted by the EMI auto-pay (a recurring transaction)
            "is_auto_paid": bool(txn and txn.recurring_transaction_id),
            "transaction_date": txn.txn_date if txn else None,
            "transaction_description": txn.description if txn else None,
            "transaction_amount": txn.amount if txn else None,
            "account_name": txn.account.name if txn and txn.account else None,
        }

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def load_payments(db: Session, liability: Liability):
        """Payments of the liability in ledger order, with their transaction."""
        payments = (
            db.query(LiabilityPayment)
            .options(
                joinedload(LiabilityPayment.transaction).joinedload(Transaction.account),
            )
            .filter(LiabilityPayment.liability_id == liability.id)
            .all()
        )
        return LiabilityService.ordered_payments(payments)

    @staticmethod
    def get_all(db: Session, liability: Liability):
        """Oldest first, with the outstanding principal after each payment."""
        payments = LiabilityPaymentService.load_payments(db, liability)
        ledger = LiabilityService.run_ledger(liability, payments, liability.rate_changes)
        return [
            LiabilityPaymentService.map_payment(payment, row)
            for payment, row in zip(payments, ledger["rows"])
        ]

    @staticmethod
    def get_mapped(db: Session, liability: Liability, payment_id):
        return next(
            (
                row
                for row in LiabilityPaymentService.get_all(db, liability)
                if row["id"] == payment_id
            ),
            None,
        )

    @staticmethod
    def get_by_id(db: Session, liability: Liability, payment_id):
        return (
            db.query(LiabilityPayment)
            .filter(
                LiabilityPayment.id == payment_id,
                LiabilityPayment.liability_id == liability.id,
            )
            .first()
        )

    # -----------------------------
    # Validation helpers
    # -----------------------------
    @staticmethod
    def validate_transaction(
        db: Session,
        transaction_id,
        user_id,
        payment_id=None,
    ):
        txn = (
            db.query(Transaction)
            .filter(
                Transaction.id == transaction_id,
                Transaction.user_id == user_id,
            )
            .first()
        )
        if not txn:
            raise HTTPException(
                status_code=400,
                detail="Transaction not found.",
            )

        if txn.amount is None or Decimal(str(txn.amount)) >= 0:
            raise HTTPException(
                status_code=400,
                detail="Only money out transactions can be linked to a payment.",
            )

        query = db.query(LiabilityPayment).filter(
            LiabilityPayment.transaction_id == transaction_id,
        )
        if payment_id:
            query = query.filter(LiabilityPayment.id != payment_id)

        if query.first():
            raise HTTPException(
                status_code=400,
                detail="Transaction is already linked to another liability payment.",
            )

    @staticmethod
    def validate(
        db: Session,
        liability: Liability,
        data,
        user_id,
        payment: LiabilityPayment | None = None,
        today: date | None = None,
    ):
        today = today or date.today()

        if data.payment_date < liability.start_date:
            raise HTTPException(
                status_code=400,
                detail="Payment date must be on or after the liability start date.",
            )

        if data.payment_date > today:
            raise HTTPException(
                status_code=400,
                detail="Payment date cannot be in the future.",
            )

        if data.transaction_id is not None:
            LiabilityPaymentService.validate_transaction(
                db,
                data.transaction_id,
                user_id,
                payment.id if payment else None,
            )

        # The ledger with this payment added / changed must still be valid
        candidate = {
            **data.model_dump(),
            "id": payment.id if payment else None,
            "created_at": payment.created_at if payment else None,
        }
        others = [
            item
            for item in LiabilityPaymentService.load_payments(db, liability)
            if payment is None or item.id != payment.id
        ]
        LiabilityService.run_ledger(
            liability,
            LiabilityService.ordered_payments([*others, candidate]),
            liability.rate_changes,
        )

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(
        db: Session,
        liability: Liability,
        data: LiabilityPaymentCreate,
        user_id,
        today: date | None = None,
    ):
        if liability.status != LiabilityStatus.ACTIVE:
            raise HTTPException(
                status_code=400,
                detail="Liability is closed. Reopen it to add payments.",
            )

        LiabilityPaymentService.validate(
            db,
            liability,
            data,
            user_id,
            today=today,
        )

        payment = LiabilityPayment(
            **data.model_dump(),
            liability_id=liability.id,
            user_id=user_id,
        )

        db.add(payment)
        db.commit()
        return LiabilityPaymentService.get_mapped(db, liability, payment.id)

    @staticmethod
    def update(
        db: Session,
        liability: Liability,
        payment_id,
        data: LiabilityPaymentUpdate,
        user_id,
        today: date | None = None,
    ):
        payment = LiabilityPaymentService.get_by_id(db, liability, payment_id)
        if not payment:
            return None

        LiabilityPaymentService.validate(
            db,
            liability,
            data,
            user_id,
            payment,
            today,
        )

        for key, value in data.model_dump().items():
            setattr(payment, key, value)

        db.commit()
        return LiabilityPaymentService.get_mapped(db, liability, payment_id)

    @staticmethod
    def delete(db: Session, liability: Liability, payment_id):
        payment = LiabilityPaymentService.get_by_id(db, liability, payment_id)
        if not payment:
            return False

        # Removing a payment only raises the outstanding principal, so the
        # remaining payments always stay valid. A linked transaction is kept.
        db.delete(payment)
        db.commit()
        return True

    # -----------------------------
    # Record due EMIs
    # -----------------------------
    @staticmethod
    def record_due(
        db: Session,
        liability: Liability,
        data: LiabilityRecordDueRequest,
        user_id,
        today: date | None = None,
    ):
        """
        Adds an EMI payment for every unpaid instalment due up to
        `data.up_to` (default / at most today), on its due date. Catches up
        an existing loan in one go, or marks this month's EMI as paid. The
        last EMI is cut down to what is left; nothing is added once the
        loan is repaid.
        """
        today = today or date.today()

        if liability.status != LiabilityStatus.ACTIVE:
            raise HTTPException(
                status_code=400,
                detail="Liability is closed. Reopen it to add payments.",
            )

        original_emi = LiabilityService.original_emi(liability)
        if original_emi is None or liability.first_emi_date is None:
            raise HTTPException(
                status_code=400,
                detail="Liability has no EMI schedule. Set the tenure or EMI amount.",
            )

        up_to = min(data.up_to or today, today)
        existing = LiabilityPaymentService.load_payments(db, liability)
        emi_paid_count = len(
            [x for x in existing if x.payment_type == LiabilityPaymentType.EMI]
        )
        last_number = min(
            count_due(liability.first_emi_date, up_to),
            MAX_TENURE_MONTHS,
        )

        candidates = []
        for number in range(emi_paid_count + 1, last_number + 1):
            payment_date = due_date(liability.first_emi_date, number)
            candidates.append({
                "payment_date": payment_date,
                "payment_type": LiabilityPaymentType.EMI,
                # the EMI in force on the due date (a rate change may have revised it)
                "amount": LiabilityService.terms_on(liability, payment_date)[1],
                "principal_component": None,
                "interest_component": None,
                "fit": True,
            })

        ordered = LiabilityService.ordered_payments([*existing, *candidates])
        ledger = LiabilityService.run_ledger(liability, ordered, liability.rate_changes)

        created = []
        for item, row in zip(ordered, ledger["rows"]):
            if not isinstance(item, dict) or row["skipped"]:
                continue
            payment = LiabilityPayment(
                liability_id=liability.id,
                payment_date=item["payment_date"],
                payment_type=LiabilityPaymentType.EMI,
                amount=row["amount"],
                user_id=user_id,
            )
            db.add(payment)
            created.append(payment)

        db.commit()

        created_ids = {payment.id for payment in created}
        payments = [
            row
            for row in LiabilityPaymentService.get_all(db, liability)
            if row["id"] in created_ids
        ]

        db.refresh(liability)
        return {
            "payments_created": len(payments),
            "amount_recorded": money(
                sum((Decimal(str(x["amount"])) for x in payments), ZERO)
            ),
            "payments": payments,
            "liability": LiabilityService.map_liability(liability, today),
        }
