import logging
from datetime import date
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.constants.recurring_transaction import (
    MAX_POSTINGS_PER_RUN,
    RecurringStatus,
)
from app.models.models import Account, Transaction
from app.models.recurring_transaction import RecurringTransaction
from app.services.recurring_transaction_service import (
    RecurringTransactionService,
)
from app.services.update_account_balance import update_account_balance

logger = logging.getLogger(__name__)


class RecurringTransactionPostingService:
    """
    Posts due occurrences of recurring transactions into the
    `transactions` table - no manual entry needed.

    For every ACTIVE recurring transaction with next_run_date <= today:
    - one normal transaction row is created per due schedule date
      (catching up on every date missed since the last run)
    - the account balance is updated, same as a manual entry
    - last_run_date / occurrences_count / next_run_date move forward
    - the schedule is COMPLETED once the end date / max occurrences is hit

    Each recurring transaction is posted in its own database transaction
    with its row locked, so runs can overlap (several workers, cron and
    the API at the same time) without posting an occurrence twice. The
    unique (recurring_transaction_id, recurring_occurrence_date) index on
    transactions is the final guard.
    """

    # -----------------------------
    # Building rows
    # -----------------------------
    @staticmethod
    def build_transaction(
        item: RecurringTransaction,
        occurrence_date: date,
    ) -> Transaction:
        return Transaction(
            txn_date=occurrence_date,
            description=item.description or item.name,
            amount=item.amount,
            type_id=item.type_id,
            category_id=item.category_id,
            subcategory_id=item.subcategory_id,
            account_id=item.account_id,
            user_id=item.user_id,
            recurring_transaction_id=item.id,
            recurring_occurrence_date=occurrence_date,
        )

    @staticmethod
    def post_due_occurrences(
        db: Session,
        item: RecurringTransaction,
        today: date,
        limit: int | None = None,
    ) -> list[Transaction]:
        """
        Adds (does not commit) one transaction per due occurrence of
        `item` up to and including `today`, and moves the schedule on.
        At most `limit` (default MAX_POSTINGS_PER_RUN) rows per call.
        The EMI auto-pay of a loan posts the EMI of every date instead
        (see LiabilityAutoPayService).
        """
        if item.liability_id is not None:
            # imported here - the auto-pay service builds on this one
            from app.services.liability_auto_pay_service import LiabilityAutoPayService

            return LiabilityAutoPayService.post_due_occurrences(db, item, today, limit)

        limit = limit or MAX_POSTINGS_PER_RUN

        account = (
            db.query(Account)
            .filter(
                Account.id == item.account_id,
                Account.user_id == item.user_id,
            )
            .first()
        )
        if not account:
            raise ValueError("Account not found.")

        rows = []
        while (
            item.next_run_date is not None
            and item.next_run_date <= today
            and len(rows) < limit
        ):
            occurrence_date = item.next_run_date
            rows.append(
                RecurringTransactionPostingService.build_transaction(
                    item,
                    occurrence_date,
                )
            )
            item.last_run_date = occurrence_date
            item.occurrences_count = (item.occurrences_count or 0) + 1
            item.next_run_date = RecurringTransactionService.calculate_next_run_date(item)

        if rows:
            db.add_all(rows)
            update_account_balance(
                db,
                item.account_id,
                Decimal(str(item.amount)) * len(rows),
            )

        if item.next_run_date is None:
            item.status = RecurringStatus.COMPLETED

        return rows

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def due_query(db: Session, today: date, user_id=None):
        query = db.query(RecurringTransaction).filter(
            RecurringTransaction.status == RecurringStatus.ACTIVE,
            RecurringTransaction.next_run_date.isnot(None),
            RecurringTransaction.next_run_date <= today,
        )
        if user_id is not None:
            query = query.filter(RecurringTransaction.user_id == user_id)
        return query

    # -----------------------------
    # Processing
    # -----------------------------
    @staticmethod
    def process_item(db: Session, recurring_id, today: date):
        """
        Posts one recurring transaction and commits. Returns None when it
        is no longer due or is being posted by another run right now.
        """
        item = (
            RecurringTransactionPostingService.due_query(db, today)
            .filter(RecurringTransaction.id == recurring_id)
            .with_for_update(skip_locked=True)
            .first()
        )
        if not item:
            return None

        rows = RecurringTransactionPostingService.post_due_occurrences(
            db,
            item,
            today,
        )
        db.commit()

        return {
            "recurring_transaction_id": item.id,
            "name": item.name,
            "transactions_created": len(rows),
            "posted_dates": [row.recurring_occurrence_date for row in rows],
            # EMI auto-pay amounts differ per date - add up what was posted
            "amount_posted": sum((Decimal(str(row.amount)) for row in rows), Decimal("0")).quantize(Decimal("0.01")),
            "status": item.status,
            "next_run_date": item.next_run_date,
            "error": None,
        }

    @staticmethod
    def process_due(
        db: Session,
        today: date | None = None,
        user_id=None,
    ):
        """
        Posts every due recurring transaction - of one user, or of all
        users when user_id is None (background scheduler / cron).
        A failing recurring transaction is rolled back and reported;
        the others are still posted.
        """
        today = today or date.today()

        due = (
            RecurringTransactionPostingService.due_query(db, today, user_id)
            .with_entities(
                RecurringTransaction.id,
                RecurringTransaction.name,
            )
            .order_by(
                RecurringTransaction.next_run_date,
                RecurringTransaction.name,
            )
            .all()
        )

        items = []
        for recurring_id, name in due:
            try:
                result = RecurringTransactionPostingService.process_item(
                    db,
                    recurring_id,
                    today,
                )
            except Exception as error:
                db.rollback()
                logger.exception(
                    "Posting recurring transaction %s (%s) failed",
                    recurring_id,
                    name,
                )
                items.append({
                    "recurring_transaction_id": recurring_id,
                    "name": name,
                    "error": RecurringTransactionPostingService.error_message(error),
                })
                continue

            if result:
                items.append(result)

        return {
            "run_date": today,
            "recurring_processed": len([x for x in items if not x.get("error")]),
            "transactions_created": sum(x.get("transactions_created", 0) for x in items),
            "completed_count": len(
                [x for x in items if x.get("status") == RecurringStatus.COMPLETED]
            ),
            "failed_count": len([x for x in items if x.get("error")]),
            "items": items,
        }

    @staticmethod
    def error_message(error: Exception) -> str:
        if isinstance(error, ValueError):
            return str(error)
        if isinstance(error, IntegrityError):
            return "A transaction for this occurrence already exists."
        return "Posting failed. Please try again later."
