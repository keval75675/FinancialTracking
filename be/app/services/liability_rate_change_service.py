from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.constants.liability import (
    InterestType,
    LiabilityStatus,
    RateAdjustment,
)
from app.models.liability import Liability, LiabilityRateChange
from app.schemas.liability import (
    LiabilityRateChangeCreate,
    LiabilityRateChangeUpdate,
)
from app.services.liability_service import LiabilityService
from app.utils.liability_calculator import (
    calculate_emi,
    count_due,
    money,
    monthly_interest,
    ordered_rate_changes,
    project_schedule,
    schedule_totals,
    terms_on,
)


class LiabilityRateChangeService:
    """
    Floating rate changes of a loan (e.g. the bank passing on a repo rate
    change). A change applies from its effective date on: payments before
    it keep the old rate, instalments from it on use the new rate - and the
    new EMI when the lender revised it (adjustment EMI).
    """

    # -----------------------------
    # Mapping / derived values
    # -----------------------------
    @staticmethod
    def previous_terms(liability: Liability, rate_changes, on_date: date):
        """(rate, EMI) in force the day before `on_date`."""
        return terms_on(
            [x for x in rate_changes if x.effective_date < on_date],
            on_date,
            liability.interest_rate,
            LiabilityService.original_emi(liability),
        )

    @staticmethod
    def map_rate_change(liability: Liability, change: LiabilityRateChange, today: date):
        previous_rate, previous_emi = LiabilityRateChangeService.previous_terms(
            liability,
            liability.rate_changes,
            change.effective_date,
        )
        new_emi = change.emi_amount if change.emi_amount is not None else previous_emi

        return {
            "id": change.id,
            "liability_id": change.liability_id,
            "effective_date": change.effective_date,
            "interest_rate": change.interest_rate,
            "adjustment": change.adjustment,
            "emi_amount": change.emi_amount,
            "remarks": change.remarks,
            "user_id": change.user_id,
            "created_at": change.created_at,
            "updated_at": change.updated_at,
            "previous_interest_rate": Decimal(str(previous_rate)),
            "previous_emi": money(previous_emi) if previous_emi is not None else None,
            "new_emi": money(new_emi) if new_emi is not None else None,
            "is_upcoming": change.effective_date > today,
        }

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def get_all(liability: Liability, today: date | None = None):
        """Oldest first."""
        today = today or date.today()
        return [
            LiabilityRateChangeService.map_rate_change(liability, change, today)
            for change in ordered_rate_changes(liability.rate_changes)
        ]

    @staticmethod
    def get_by_id(db: Session, liability: Liability, change_id):
        return (
            db.query(LiabilityRateChange)
            .filter(
                LiabilityRateChange.id == change_id,
                LiabilityRateChange.liability_id == liability.id,
            )
            .first()
        )

    @staticmethod
    def get_mapped(db: Session, liability: Liability, change_id, today: date | None = None):
        db.refresh(liability)
        return next(
            (
                row
                for row in LiabilityRateChangeService.get_all(liability, today)
                if row["id"] == change_id
            ),
            None,
        )

    # -----------------------------
    # Effect of a change (validation + preview)
    # -----------------------------
    @staticmethod
    def evaluate(
        liability: Liability,
        data,
        change: LiabilityRateChange | None = None,
    ):
        """
        Effect of the rate change `data` (replacing `change` when editing)
        from its effective date on, and the EMI to store. Raises 400 when
        the change cannot apply.
        """
        if liability.interest_type != InterestType.REDUCING:
            raise HTTPException(
                status_code=400,
                detail="Rate changes apply to reducing balance loans only.",
            )

        if data.effective_date <= liability.start_date:
            raise HTTPException(
                status_code=400,
                detail="Effective date must be after the loan start date.",
            )

        others = [
            x for x in liability.rate_changes
            if change is None or x.id != change.id
        ]
        if any(x.effective_date == data.effective_date for x in others):
            raise HTTPException(
                status_code=400,
                detail=f"A rate change on {data.effective_date} already exists.",
            )

        prior = [x for x in others if x.effective_date < data.effective_date]
        previous_rate, previous_emi = LiabilityRateChangeService.previous_terms(
            liability,
            others,
            data.effective_date,
        )

        # outstanding on the effective date: payments before it, at the rates of their time
        payments = [
            x for x in LiabilityService.ordered_payments(liability.payments)
            if x.payment_date < data.effective_date
        ]
        outstanding = LiabilityService.run_ledger(liability, payments, prior)["outstanding_principal"]

        result = {
            "effective_date": data.effective_date,
            "previous_interest_rate": Decimal(str(previous_rate)),
            "interest_rate": data.interest_rate,
            "adjustment": data.adjustment,
            "outstanding_principal": outstanding,
            "previous_emi": None,
            "new_emi": None,
            "emi_to_store": None,
        }

        has_schedule = previous_emi is not None and liability.first_emi_date is not None
        if not has_schedule:
            if data.adjustment == RateAdjustment.EMI:
                raise HTTPException(
                    status_code=400,
                    detail="Liability has no EMI schedule - only the rate can change.",
                )
            return result

        # first instalment due on / after the effective date
        first_number = count_due(liability.first_emi_date, data.effective_date - timedelta(days=1)) + 1

        def project(rate_changes):
            return project_schedule(
                outstanding,
                liability.principal_amount,
                liability.interest_rate,
                liability.interest_type,
                LiabilityService.original_emi(liability),
                liability.first_emi_date,
                first_number=first_number,
                rate_changes=rate_changes,
            )

        # the old rate continuing (later changes are left out - this one comes first)
        before = project(prior)

        if data.adjustment == RateAdjustment.EMI:
            if data.emi_amount is not None:
                new_emi = data.emi_amount
            elif not before:
                raise HTTPException(
                    status_code=400,
                    detail="Nothing is left to repay on the effective date.",
                )
            else:
                # ends when it would have at the old rate
                new_emi = calculate_emi(
                    outstanding,
                    data.interest_rate,
                    len(before),
                    InterestType.REDUCING,
                )
        else:
            new_emi = money(previous_emi)

        if outstanding > 0:
            interest = monthly_interest(
                outstanding,
                liability.principal_amount,
                data.interest_rate,
                liability.interest_type,
            )
            if new_emi <= interest:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"The EMI of {new_emi} does not cover the monthly interest of "
                        f"{interest} at {data.interest_rate}% - revise the EMI."
                    ),
                )

        virtual = {
            "effective_date": data.effective_date,
            "interest_rate": data.interest_rate,
            "emi_amount": new_emi if data.adjustment == RateAdjustment.EMI else None,
        }
        after = project([*prior, virtual])
        if outstanding > 0 and (not after or after[-1]["closing_balance"] > 0):
            raise HTTPException(
                status_code=400,
                detail=f"At {data.interest_rate}% the EMI does not repay the loan in time - revise the EMI.",
            )

        before_totals = schedule_totals(before)
        after_totals = schedule_totals(after)
        result.update({
            "previous_emi": money(previous_emi),
            "new_emi": money(new_emi),
            "emi_to_store": virtual["emi_amount"],
            "remaining_emis_before": before_totals["instalments"],
            "remaining_emis_after": after_totals["instalments"],
            "remaining_interest_before": before_totals["total_interest"],
            "remaining_interest_after": after_totals["total_interest"],
            "end_date_before": before_totals["end_date"],
            "end_date_after": after_totals["end_date"],
        })
        return result

    @staticmethod
    def validate_loan(liability: Liability, rate_changes):
        """
        With all its rate changes the loan must still work: no payment
        repays more than what is outstanding, and the EMI still repays an
        active loan.
        """
        ledger = LiabilityService.run_ledger(
            liability,
            LiabilityService.ordered_payments(liability.payments),
            rate_changes,
        )

        original_emi = LiabilityService.original_emi(liability)
        if (
            liability.status != LiabilityStatus.ACTIVE
            or original_emi is None
            or liability.first_emi_date is None
            or ledger["outstanding_principal"] <= 0
        ):
            return

        rows = project_schedule(
            ledger["outstanding_principal"],
            liability.principal_amount,
            liability.interest_rate,
            liability.interest_type,
            original_emi,
            liability.first_emi_date,
            first_number=ledger["emi_paid_count"] + 1,
            rate_changes=rate_changes,
        )
        if not rows or rows[-1]["closing_balance"] > 0:
            raise HTTPException(
                status_code=400,
                detail="With these rate changes the EMI no longer repays the loan - revise the EMI.",
            )

    @staticmethod
    def preview(
        liability: Liability,
        data: LiabilityRateChangeCreate,
        change: LiabilityRateChange | None = None,
    ):
        result = LiabilityRateChangeService.evaluate(liability, data, change)
        result.pop("emi_to_store")
        return result

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(
        db: Session,
        liability: Liability,
        data: LiabilityRateChangeCreate,
        user_id,
        today: date | None = None,
    ):
        effect = LiabilityRateChangeService.evaluate(liability, data)

        change = LiabilityRateChange(
            liability_id=liability.id,
            effective_date=data.effective_date,
            interest_rate=data.interest_rate,
            adjustment=data.adjustment,
            emi_amount=effect["emi_to_store"],
            remarks=data.remarks,
            user_id=user_id,
        )
        LiabilityRateChangeService.validate_loan(liability, [*liability.rate_changes, change])

        db.add(change)
        db.commit()
        return LiabilityRateChangeService.get_mapped(db, liability, change.id, today)

    @staticmethod
    def update(
        db: Session,
        liability: Liability,
        change_id,
        data: LiabilityRateChangeUpdate,
        today: date | None = None,
    ):
        change = LiabilityRateChangeService.get_by_id(db, liability, change_id)
        if not change:
            return None

        effect = LiabilityRateChangeService.evaluate(liability, data, change)
        updated = {
            "effective_date": data.effective_date,
            "interest_rate": data.interest_rate,
            "emi_amount": effect["emi_to_store"],
        }
        LiabilityRateChangeService.validate_loan(
            liability,
            [x if x.id != change.id else updated for x in liability.rate_changes],
        )

        change.effective_date = data.effective_date
        change.interest_rate = data.interest_rate
        change.adjustment = data.adjustment
        change.emi_amount = effect["emi_to_store"]
        change.remarks = data.remarks

        db.commit()
        return LiabilityRateChangeService.get_mapped(db, liability, change_id, today)

    @staticmethod
    def delete(db: Session, liability: Liability, change_id):
        change = LiabilityRateChangeService.get_by_id(db, liability, change_id)
        if not change:
            return False

        # the earlier rate applies again - payments are split at it
        LiabilityRateChangeService.validate_loan(
            liability,
            [x for x in liability.rate_changes if x.id != change.id],
        )

        db.delete(change)
        db.commit()
        return True
