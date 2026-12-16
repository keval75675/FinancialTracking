from datetime import date

from sqlalchemy.orm import Session

from app.constants.liability import LiabilityStatus
from app.models.liability import Liability
from app.services.liability_service import LiabilityService
from app.utils.liability_calculator import field_value
from app.utils.liability_overview_calculator import (
    build_timeline,
    build_type_breakdown,
    loan_line,
    summarize,
)


class LiabilityOverviewService:
    """
    Liabilities tab of the financial overview - as of today, from the
    stored loans, payments and rate changes (no date filter). Nothing is
    stored; the totals are the same as the Liabilities page summary.
    """

    @staticmethod
    def timeline_loan(item: Liability, mapped: dict) -> dict:
        """
        Input of build_timeline for one loan: the outstanding after every
        payment (ledger) and the closing balance of every remaining EMI.
        """
        payments = LiabilityService.ordered_payments(item.payments)
        ledger = LiabilityService.run_ledger(item, payments, item.rate_changes)
        history = [
            (field_value(payment, "payment_date"), row["outstanding_after"])
            for payment, row in zip(payments, ledger["rows"])
        ]

        schedule = []
        original_emi = LiabilityService.original_emi(item)
        if mapped["has_schedule"] and not mapped["is_fully_paid"]:
            schedule = [
                (row["due_date"], row["closing_balance"])
                for row in LiabilityService.remaining_schedule(item, ledger, original_emi)
            ]

        return {
            "id": item.id,
            "name": item.name,
            "liability_type": item.liability_type,
            "start_date": item.start_date,
            "principal_amount": item.principal_amount,
            "outstanding_principal": mapped["outstanding_principal"],
            "projected_end_date": mapped["projected_end_date"],
            "history": history,
            "schedule": schedule,
        }

    @staticmethod
    def get_liabilities(
        db: Session,
        user_id,
        today: date | None = None,
    ):
        today = today or date.today()

        # active first, soonest due first (same order as the Liabilities page)
        items = LiabilityService.get_all(db, user_id, today=today)
        summary = summarize(items)

        active_models = LiabilityService.apply_filters(
            LiabilityService.base_query(db, user_id),
            status=LiabilityStatus.ACTIVE,
        ).all()
        mapped_by_id = {str(x["id"]): x for x in items}
        # biggest loan at the bottom of the stacked chart
        timeline_loans = sorted(
            (
                LiabilityOverviewService.timeline_loan(model, mapped_by_id[str(model.id)])
                for model in active_models
            ),
            key=lambda x: (-x["outstanding_principal"], x["name"].lower()),
        )

        return {
            "as_of": today,
            "summary": summary,
            "by_type": build_type_breakdown(items),
            "loans": [loan_line(x, summary["total_outstanding"]) for x in items],
            "timeline": build_timeline(timeline_loans, today),
        }
