from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from app.constants.liability import (
    DUE_SOON_DAYS,
    InterestType,
    LiabilityPaymentType,
    LiabilityStatus,
    LiabilityType,
    RateAdjustment,
)
from app.models.liability import Liability
from app.models.recurring_transaction import RecurringTransaction
from app.schemas.liability import (
    LiabilityCalculateRequest,
    LiabilityCreate,
    LiabilityStatusUpdate,
    LiabilityUpdate,
)
from app.utils.liability_calculator import (
    ZERO,
    apply_payments,
    calculate_emi,
    count_due,
    due_date,
    field_value,
    money,
    project_schedule,
    schedule_totals,
    terms_on,
)


class LiabilityService:

    # -----------------------------
    # Payments in ledger order
    # -----------------------------
    @staticmethod
    def ordered_payments(payments):
        """
        Oldest first. Payments of the same date: EMI, then prepayment, then
        charges; then in the order they were recorded. Works on models and
        on dicts (payments not saved yet).
        """
        def key(item):
            created_at = field_value(item, "created_at")
            return (
                field_value(item, "payment_date"),
                LiabilityPaymentType.LEDGER_ORDER.get(
                    field_value(item, "payment_type"),
                    len(LiabilityPaymentType.LEDGER_ORDER),
                ),
                # not saved yet = recorded last
                created_at is None,
                created_at or datetime.min,
                str(field_value(item, "id") or ""),
            )

        return sorted(payments, key=key)

    @staticmethod
    def run_ledger(terms, payments, rate_changes=None):
        """
        apply_payments with the loan terms of `terms` (a liability or the
        data it is being updated with) and its rate changes. Raises 400
        when a payment would repay more than the outstanding principal.
        """
        try:
            return apply_payments(
                terms.principal_amount,
                terms.interest_rate,
                terms.interest_type,
                payments,
                rate_changes,
            )
        except ValueError as error:
            raise HTTPException(
                status_code=400,
                detail=str(error),
            )

    # -----------------------------
    # Mapping / derived values
    # -----------------------------
    @staticmethod
    def original_emi(terms):
        """
        EMI the loan was taken with: as per the lender, or calculated from
        principal, rate and tenure. None when the liability has no EMI
        schedule.
        """
        if terms.emi_amount is not None:
            return money(terms.emi_amount)
        if terms.tenure_months:
            return calculate_emi(
                terms.principal_amount,
                terms.interest_rate,
                terms.tenure_months,
                terms.interest_type,
            )
        return None

    @staticmethod
    def terms_on(item: Liability, on_date: date):
        """(interest rate, EMI) in force on `on_date` - after the rate changes up to it."""
        return terms_on(
            item.rate_changes,
            on_date,
            item.interest_rate,
            LiabilityService.original_emi(item),
        )

    @staticmethod
    def remaining_schedule(item: Liability, ledger: dict, original_emi):
        """
        Instalments left, numbered after the EMIs paid. Every instalment
        uses the rate / EMI in force on its due date.
        """
        return project_schedule(
            ledger["outstanding_principal"],
            item.principal_amount,
            item.interest_rate,
            item.interest_type,
            original_emi,
            item.first_emi_date,
            first_number=ledger["emi_paid_count"] + 1,
            rate_changes=item.rate_changes,
        )

    @staticmethod
    def map_liability(item: Liability, today: date | None = None):
        today = today or date.today()

        ledger = LiabilityService.run_ledger(
            item,
            LiabilityService.ordered_payments(item.payments),
            item.rate_changes,
        )
        outstanding = ledger["outstanding_principal"]
        is_open = item.status == LiabilityStatus.ACTIVE
        is_fully_paid = outstanding <= 0

        original_emi = LiabilityService.original_emi(item)
        has_schedule = original_emi is not None and item.first_emi_date is not None
        current_rate, current_emi = LiabilityService.terms_on(item, today)

        schedule = {
            "monthly_emi": None,
            "original_emi": None,
            "end_date": None,
            "total_interest": None,
            "total_payable": None,
            "next_due_date": None,
            "days_to_next_due": None,
            "overdue_emis": 0,
            "is_overdue": False,
            "is_due_soon": False,
            "remaining_emis": None,
            "remaining_interest": None,
            "projected_end_date": None,
        }

        if has_schedule:
            # as per the terms the loan was taken with (no rate changes)
            planned = schedule_totals(
                project_schedule(
                    item.principal_amount,
                    item.principal_amount,
                    item.interest_rate,
                    item.interest_type,
                    original_emi,
                    item.first_emi_date,
                )
            )
            schedule.update({
                "monthly_emi": money(current_emi),
                "original_emi": original_emi,
                "end_date": planned["end_date"],
                "total_interest": planned["total_interest"],
                "total_payable": planned["total_payable"],
                "remaining_emis": 0,
                "remaining_interest": money(0),
            })

        if has_schedule and is_open and not is_fully_paid:
            remaining = schedule_totals(
                LiabilityService.remaining_schedule(item, ledger, original_emi)
            )
            emi_paid_count = ledger["emi_paid_count"]
            next_due_date = due_date(item.first_emi_date, emi_paid_count + 1)
            days_to_next_due = (next_due_date - today).days

            # instalments due before today that are not paid yet
            overdue_emis = max(
                min(
                    count_due(item.first_emi_date, today - timedelta(days=1)),
                    emi_paid_count + remaining["instalments"],
                ) - emi_paid_count,
                0,
            )

            schedule.update({
                "next_due_date": next_due_date,
                "days_to_next_due": days_to_next_due,
                "overdue_emis": overdue_emis,
                "is_overdue": overdue_emis > 0,
                "is_due_soon": overdue_emis == 0 and 0 <= days_to_next_due <= DUE_SOON_DAYS,
                "remaining_emis": remaining["instalments"],
                "remaining_interest": remaining["total_interest"],
                "projected_end_date": remaining["end_date"],
            })

        principal = Decimal(str(item.principal_amount))

        auto_pay = None
        if item.auto_pay is not None:
            # imported here - the auto-pay service builds on this one
            from app.services.liability_auto_pay_service import LiabilityAutoPayService

            auto_pay = LiabilityAutoPayService.map_auto_pay(item.auto_pay, item)

        return {
            "id": item.id,
            "name": item.name,
            "liability_type": item.liability_type,
            "lender_name": item.lender_name,
            "account_number": item.account_number,
            "principal_amount": item.principal_amount,
            "interest_rate": item.interest_rate,
            "interest_type": item.interest_type,
            "start_date": item.start_date,
            "tenure_months": item.tenure_months,
            "first_emi_date": item.first_emi_date,
            "emi_amount": item.emi_amount,
            "status": item.status,
            "closed_date": item.closed_date,
            "remarks": item.remarks,
            "user_id": item.user_id,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "current_interest_rate": Decimal(str(current_rate)),
            "rate_changes_count": len(item.rate_changes),
            "has_schedule": has_schedule,
            "payments_count": ledger["payments_count"],
            "emi_paid_count": ledger["emi_paid_count"],
            "total_paid": ledger["total_paid"],
            "principal_paid": ledger["principal_paid"],
            "interest_paid": ledger["interest_paid"],
            "charges_paid": ledger["charges_paid"],
            "last_payment_date": ledger["last_payment_date"],
            "outstanding_principal": outstanding,
            "progress_percentage": money(
                ledger["principal_paid"] * 100 / principal if principal > 0 else 0
            ),
            "is_fully_paid": is_fully_paid,
            "auto_pay": auto_pay,
            **schedule,
        }

    # -----------------------------
    # Calculator / schedule
    # -----------------------------
    @staticmethod
    def calculate(data: LiabilityCalculateRequest):
        emi_amount = calculate_emi(
            data.principal_amount,
            data.interest_rate,
            data.tenure_months,
            data.interest_type,
        )
        rows = project_schedule(
            data.principal_amount,
            data.principal_amount,
            data.interest_rate,
            data.interest_type,
            emi_amount,
            data.first_emi_date,
        )
        return {
            "emi_amount": emi_amount,
            "first_emi_date": data.first_emi_date,
            "rows": rows,
            **schedule_totals(rows),
        }

    @staticmethod
    def get_schedule(item: Liability, today: date | None = None):
        """
        Remaining repayment schedule of the outstanding principal - every
        instalment at the rate / EMI in force on its due date.
        """
        original_emi = LiabilityService.original_emi(item)
        if original_emi is None or item.first_emi_date is None:
            raise HTTPException(
                status_code=400,
                detail="Liability has no EMI schedule. Set the tenure or EMI amount.",
            )

        ledger = LiabilityService.run_ledger(
            item,
            LiabilityService.ordered_payments(item.payments),
            item.rate_changes,
        )

        rows = []
        if item.status == LiabilityStatus.ACTIVE:
            rows = LiabilityService.remaining_schedule(item, ledger, original_emi)

        _, current_emi = LiabilityService.terms_on(item, today or date.today())
        return {
            "liability_id": item.id,
            "name": item.name,
            "outstanding_principal": ledger["outstanding_principal"],
            "monthly_emi": money(current_emi),
            "rows": rows,
            **schedule_totals(rows),
        }

    # -----------------------------
    # Validation helpers
    # -----------------------------
    @staticmethod
    def is_duplicate(
        db: Session,
        user_id,
        name,
        liability_id=None,
    ):
        # exact, case-insensitive match (ilike would treat % and _ as wildcards)
        query = db.query(Liability).filter(
            Liability.user_id == user_id,
            func.lower(Liability.name) == name.lower(),
        )

        if liability_id:
            query = query.filter(Liability.id != liability_id)

        return query.first()

    @staticmethod
    def validate_terms(item: Liability, data):
        """
        The payments already recorded must still fit the new terms: none
        before the start date, none repaying more than the principal.
        """
        if any(payment.payment_date < data.start_date for payment in item.payments):
            raise HTTPException(
                status_code=400,
                detail="Payments exist before the start date.",
            )

        if item.closed_date is not None and item.closed_date < data.start_date:
            raise HTTPException(
                status_code=400,
                detail="Closed date must be on or after start date.",
            )

        if item.rate_changes:
            if data.interest_type != InterestType.REDUCING:
                raise HTTPException(
                    status_code=400,
                    detail="Rate changes apply to reducing balance loans only. Delete the rate changes first.",
                )
            if any(change.effective_date <= data.start_date for change in item.rate_changes):
                raise HTTPException(
                    status_code=400,
                    detail="Rate changes exist on or before the start date.",
                )
            has_schedule = data.tenure_months is not None or data.emi_amount is not None
            if not has_schedule and any(
                change.adjustment == RateAdjustment.EMI for change in item.rate_changes
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Rate changes that revised the EMI need an EMI schedule.",
                )

        LiabilityService.run_ledger(
            data,
            LiabilityService.ordered_payments(item.payments),
            item.rate_changes,
        )

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def base_query(db: Session, user_id):
        return (
            db.query(Liability)
            .options(
                selectinload(Liability.payments),
                selectinload(Liability.rate_changes),
                selectinload(Liability.auto_pay).joinedload(RecurringTransaction.account),
                selectinload(Liability.auto_pay).joinedload(RecurringTransaction.type),
                selectinload(Liability.auto_pay).joinedload(RecurringTransaction.category),
                selectinload(Liability.auto_pay).joinedload(RecurringTransaction.subcategory),
            )
            .filter(Liability.user_id == user_id)
        )

    @staticmethod
    def apply_filters(
        query,
        status=None,
        liability_type=None,
        search=None,
    ):
        if status:
            query = query.filter(Liability.status == status)

        if liability_type:
            query = query.filter(Liability.liability_type == liability_type)

        if search:
            search = f"%{search}%"
            query = query.filter(
                (Liability.name.ilike(search))
                | (Liability.lender_name.ilike(search))
                | (Liability.account_number.ilike(search))
            )

        return query

    @staticmethod
    def get_all(
        db: Session,
        user_id,
        status=None,
        liability_type=None,
        search=None,
        today: date | None = None,
    ):
        query = LiabilityService.apply_filters(
            LiabilityService.base_query(db, user_id),
            status,
            liability_type,
            search,
        )

        results = [
            LiabilityService.map_liability(item, today)
            for item in query.all()
        ]

        # next_due_date is derived, so ordering happens here:
        # active first, soonest due first, no due date last
        return sorted(
            results,
            key=lambda x: (
                x["status"] != LiabilityStatus.ACTIVE,
                x["next_due_date"] is None,
                x["next_due_date"] or date.max,
                x["name"].lower(),
            ),
        )

    @staticmethod
    def get_by_id(db: Session, liability_id, user_id):
        return (
            LiabilityService.base_query(db, user_id)
            .filter(Liability.id == liability_id)
            .first()
        )

    @staticmethod
    def get_summary(
        db: Session,
        user_id,
        liability_type=None,
        today: date | None = None,
    ):
        query = LiabilityService.apply_filters(
            LiabilityService.base_query(db, user_id),
            liability_type=liability_type,
        )
        items = [
            LiabilityService.map_liability(item, today)
            for item in query.all()
        ]

        active = [x for x in items if x["status"] == LiabilityStatus.ACTIVE]

        def total(rows, key):
            return money(
                sum((Decimal(str(x[key] or 0)) for x in rows), ZERO)
            )

        def emi_total(rows):
            # a fully paid loan has no EMI left to pay
            return money(
                sum(
                    (x["monthly_emi"] for x in rows if x["monthly_emi"] and not x["is_fully_paid"]),
                    ZERO,
                )
            )

        total_outstanding = total(active, "outstanding_principal")
        # weighted by the rate in force today (floating rates change)
        weighted_rate = sum(
            (Decimal(str(x["outstanding_principal"])) * Decimal(str(x["current_interest_rate"])) for x in active),
            ZERO,
        )

        by_type = []
        for liability_type_value in LiabilityType.ALL:
            rows = [x for x in active if x["liability_type"] == liability_type_value]
            if not rows:
                continue
            by_type.append({
                "liability_type": liability_type_value,
                "count": len(rows),
                "total_outstanding": total(rows, "outstanding_principal"),
                "total_monthly_emi": emi_total(rows),
            })

        return {
            "total_liabilities": len(items),
            "active_count": len(active),
            "closed_count": len(
                [x for x in items if x["status"] == LiabilityStatus.CLOSED]
            ),
            "overdue_count": len([x for x in active if x["is_overdue"]]),
            "due_soon_count": len([x for x in active if x["is_due_soon"]]),
            "total_principal": total(active, "principal_amount"),
            "total_outstanding": total_outstanding,
            "total_paid": total(active, "total_paid"),
            "total_principal_paid": total(active, "principal_paid"),
            "total_interest_paid": total(active, "interest_paid"),
            "total_charges_paid": total(active, "charges_paid"),
            "total_monthly_emi": emi_total(active),
            "total_remaining_interest": total(active, "remaining_interest"),
            "average_interest_rate": money(
                weighted_rate / total_outstanding if total_outstanding > 0 else 0
            ),
            "by_type": by_type,
        }

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(
        db: Session,
        data: LiabilityCreate,
        user_id,
    ):
        if LiabilityService.is_duplicate(db, user_id, data.name):
            raise HTTPException(
                status_code=400,
                detail=f"Liability {data.name} already exists.",
            )

        item = Liability(
            **data.model_dump(),
            status=LiabilityStatus.ACTIVE,
            user_id=user_id,
        )

        db.add(item)
        db.commit()
        db.refresh(item)
        return LiabilityService.map_liability(item)

    @staticmethod
    def update(
        db: Session,
        liability_id,
        data: LiabilityUpdate,
        user_id,
    ):
        item = LiabilityService.get_by_id(db, liability_id, user_id)
        if not item:
            return None

        if LiabilityService.is_duplicate(db, user_id, data.name, liability_id):
            raise HTTPException(
                status_code=400,
                detail=f"Liability {data.name} already exists.",
            )

        LiabilityService.validate_terms(item, data)

        if item.auto_pay is not None and data.tenure_months is None and data.emi_amount is None:
            raise HTTPException(
                status_code=400,
                detail="Turn off auto-pay before removing the EMI schedule.",
            )

        for key, value in data.model_dump().items():
            setattr(item, key, value)

        if item.auto_pay is not None:
            from app.services.liability_auto_pay_service import LiabilityAutoPayService

            LiabilityAutoPayService.sync_schedule(item.auto_pay, item)

        db.commit()
        db.refresh(item)
        return LiabilityService.map_liability(item)

    @staticmethod
    def update_status(
        db: Session,
        liability_id,
        data: LiabilityStatusUpdate,
        user_id,
        today: date | None = None,
    ):
        item = LiabilityService.get_by_id(db, liability_id, user_id)
        if not item:
            return None

        if data.status == LiabilityStatus.CLOSED:
            closed_date = data.closed_date or today or date.today()
            if closed_date < item.start_date:
                raise HTTPException(
                    status_code=400,
                    detail="Closed date must be on or after start date.",
                )
            item.closed_date = closed_date
        else:
            item.closed_date = None

        item.status = data.status

        if data.remarks is not None:
            item.remarks = data.remarks

        if item.auto_pay is not None:
            from app.services.liability_auto_pay_service import LiabilityAutoPayService

            if data.status == LiabilityStatus.CLOSED:
                LiabilityAutoPayService.stop(item.auto_pay)
            else:
                LiabilityAutoPayService.restart(item.auto_pay, item, today or date.today())

        db.commit()
        db.refresh(item)
        return LiabilityService.map_liability(item)

    @staticmethod
    def delete(db: Session, liability_id, user_id):
        item = LiabilityService.get_by_id(db, liability_id, user_id)
        if not item:
            return False

        # Payments go with the liability; linked transactions are real
        # money movements and are never touched. The EMI auto-pay is turned
        # off - the transactions it posted are kept.
        if item.auto_pay is not None:
            from app.services.liability_auto_pay_service import LiabilityAutoPayService

            LiabilityAutoPayService.delete_item(db, item.auto_pay)

        db.delete(item)
        db.commit()
        return True
