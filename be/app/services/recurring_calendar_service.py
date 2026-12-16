from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.constants.recurring_transaction import (
    MAX_CALENDAR_RANGE_DAYS,
    CalendarOccurrenceStatus,
    RecurringStatus,
)
from app.models.models import Transaction
from app.models.recurring_transaction import RecurringTransaction
from app.services.recurring_transaction_service import (
    RecurringTransactionService,
)
from app.services.transaction_split_service import TransactionSplitService
from app.utils.recurring_schedule import get_occurrences


class RecurringCalendarService:
    """
    Every occurrence of the user's recurring transactions in a date range:

    - POSTED    already added to transactions (read from transactions, so
                an edited amount / category / account is shown as it is)
    - DUE       date passed, not posted yet - the next run posts it
    - SCHEDULED upcoming date
    - PAUSED    would occur, but the recurring transaction is paused

    Upcoming dates start at next_run_date (which already skips dates
    missed while paused) and respect end date / remaining occurrences,
    so the calendar shows exactly what will be posted.
    """

    # -----------------------------
    # Validation
    # -----------------------------
    @staticmethod
    def validate_range(start_date: date, end_date: date):
        if end_date < start_date:
            raise HTTPException(
                status_code=400,
                detail="End date must be on or after start date.",
            )
        if (end_date - start_date).days + 1 > MAX_CALENDAR_RANGE_DAYS:
            raise HTTPException(
                status_code=400,
                detail=f"Date range cannot be longer than {MAX_CALENDAR_RANGE_DAYS} days.",
            )

    # -----------------------------
    # Upcoming dates
    # -----------------------------
    @staticmethod
    def upcoming_dates(
        item: RecurringTransaction,
        start_date: date,
        end_date: date,
    ) -> list[date]:
        """Schedule dates of `item` from its next run date that fall in the range."""
        if item.status not in (RecurringStatus.ACTIVE, RecurringStatus.PAUSED):
            return []
        if item.next_run_date is None:
            return []

        remaining = None
        if item.max_occurrences is not None:
            remaining = item.max_occurrences - (item.occurrences_count or 0)
            if remaining <= 0:
                return []

        last = end_date if item.end_date is None else min(item.end_date, end_date)
        if last < item.next_run_date or last < start_date:
            return []

        if remaining is None:
            # only the requested range matters - at most one date per day
            after = max(item.next_run_date, start_date) - timedelta(days=1)
            limit = (last - after).days
        else:
            # every date from the next run counts towards what is left
            after = item.next_run_date - timedelta(days=1)
            limit = remaining

        dates = get_occurrences(
            **{
                **RecurringTransactionService.schedule_args(item),
                "end_date": last,
            },
            after=after,
            limit=limit,
        )
        return [value for value in dates if value >= start_date]

    @staticmethod
    def upcoming_status(item: RecurringTransaction, value: date, today: date):
        if item.status == RecurringStatus.PAUSED:
            return CalendarOccurrenceStatus.PAUSED
        if value < today:
            return CalendarOccurrenceStatus.DUE
        return CalendarOccurrenceStatus.SCHEDULED

    # -----------------------------
    # Calendar
    # -----------------------------
    @staticmethod
    def get_calendar(
        db: Session,
        user_id,
        start_date: date,
        end_date: date,
        today: date | None = None,
    ):
        RecurringCalendarService.validate_range(start_date, end_date)
        today = today or date.today()

        occurrences = RecurringCalendarService.posted_occurrences(
            db,
            user_id,
            start_date,
            end_date,
        )

        items = (
            RecurringTransactionService.base_query(db, user_id)
            .filter(
                RecurringTransaction.status.in_(
                    [RecurringStatus.ACTIVE, RecurringStatus.PAUSED]
                ),
                RecurringTransaction.next_run_date.isnot(None),
                RecurringTransaction.next_run_date <= end_date,
            )
            .all()
        )

        for item in items:
            dates = RecurringCalendarService.upcoming_dates(item, start_date, end_date)
            amounts = None
            if item.liability_id is not None:
                # EMI auto-pay: the EMI of each date (rate changes, last EMI) -
                # dates without an unpaid EMI are not posted, so not shown
                from app.services.liability_auto_pay_service import LiabilityAutoPayService

                amounts = LiabilityAutoPayService.upcoming_amounts(item.liability, dates)
                dates = [value for value in dates if value in amounts]

            for value in dates:
                occurrences.append({
                    "date": value,
                    "recurring_transaction_id": item.id,
                    "name": item.name,
                    "amount": -amounts[value] if amounts is not None else item.amount,
                    "status": RecurringCalendarService.upcoming_status(item, value, today),
                    "frequency": item.frequency,
                    "category_name": item.category.name if item.category else None,
                    "subcategory_name": item.subcategory.name if item.subcategory else None,
                    "account_name": item.account.name if item.account else None,
                    "transaction_id": None,
                    "txn_date": None,
                })

        occurrences.sort(key=lambda x: (x["date"], x["name"].lower()))

        return {
            "start_date": start_date,
            "end_date": end_date,
            "occurrences": occurrences,
        }

    @staticmethod
    def posted_occurrences(
        db: Session,
        user_id,
        start_date: date,
        end_date: date,
    ) -> list[dict]:
        rows = (
            db.query(Transaction)
            .options(
                joinedload(Transaction.recurring_transaction),
                joinedload(Transaction.category),
                joinedload(Transaction.subcategory),
                joinedload(Transaction.account),
            )
            .filter(
                Transaction.user_id == user_id,
                Transaction.recurring_transaction_id.isnot(None),
                Transaction.recurring_occurrence_date >= start_date,
                Transaction.recurring_occurrence_date <= end_date,
            )
            .all()
        )

        # a posted transaction that was split later: show the whole amount
        split_groups = TransactionSplitService.get_group_summary(
            db,
            user_id,
            [row.split_group_id for row in rows],
        )

        result = []
        for row in rows:
            split_info = split_groups.get(row.split_group_id)
            recurring = row.recurring_transaction
            result.append({
                "date": row.recurring_occurrence_date,
                "recurring_transaction_id": row.recurring_transaction_id,
                "name": recurring.name if recurring else row.description,
                "amount": split_info["total"] if split_info else Decimal(str(row.amount)),
                "status": CalendarOccurrenceStatus.POSTED,
                "frequency": recurring.frequency if recurring else "",
                "category_name": row.category.name if row.category else None,
                "subcategory_name": row.subcategory.name if row.subcategory else None,
                "account_name": row.account.name if row.account else None,
                "transaction_id": row.id,
                "txn_date": row.txn_date,
            })
        return result
