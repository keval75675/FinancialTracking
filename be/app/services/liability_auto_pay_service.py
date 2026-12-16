from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload, selectinload

from app.constants.liability import (
    AUTO_PAY_NAME_PREFIX,
    EMI_IMPORT_MATCH_DAYS,
    LiabilityPaymentType,
    LiabilityStatus,
)
from app.constants.recurring_transaction import (
    MAX_POSTINGS_PER_RUN,
    RecurringFrequency,
    RecurringStatus,
)
from app.models.liability import Liability, LiabilityPayment
from app.models.models import Account, Transaction
from app.models.recurring_transaction import RecurringTransaction
from app.schemas.liability import (
    LiabilityAutoPayCreate,
    LiabilityAutoPayUpdate,
)
from app.services.liability_service import LiabilityService
from app.services.recurring_transaction_posting_service import (
    RecurringTransactionPostingService,
)
from app.services.recurring_transaction_service import (
    RecurringTransactionService,
)
from app.services.update_account_balance import update_account_balance
from app.utils.liability_calculator import count_due, money


class LiabilityAutoPayService:
    """
    EMI auto-pay: a monthly recurring transaction linked to a loan
    (RecurringTransaction.liability_id). The recurring transaction job
    posts it like any other - but every occurrence:

    - is the EMI in force on its date (rate changes, revised EMI, the
      smaller last EMI) instead of a fixed amount
    - is skipped when that EMI was already recorded by hand
    - records the liability payment, linked to the posted transaction, in
      the same database transaction
    - stops (COMPLETED) once the loan is repaid or closed

    A paused auto-pay posts nothing - the EMIs simply show as overdue.
    """

    # -----------------------------
    # Loan state
    # -----------------------------
    @staticmethod
    def ledger(liability: Liability, payments):
        """run_ledger for the job - a broken ledger is reported, not a 400."""
        try:
            return LiabilityService.run_ledger(liability, payments, liability.rate_changes)
        except HTTPException as error:
            raise ValueError(error.detail)

    @staticmethod
    def is_payable(liability: Liability, ledger: dict) -> bool:
        return (
            liability.status == LiabilityStatus.ACTIVE
            and LiabilityService.original_emi(liability) is not None
            and liability.first_emi_date is not None
            and ledger["outstanding_principal"] > 0
        )

    @staticmethod
    def upcoming_amounts(liability: Liability, dates) -> dict:
        """
        EMI the auto-pay would post on each of `dates` - from the remaining
        schedule, so rate changes and the last EMI are applied. Dates
        without an unpaid instalment (already paid, after the loan ends,
        loan closed) are left out.
        """
        if liability is None or liability.status != LiabilityStatus.ACTIVE:
            return {}
        original_emi = LiabilityService.original_emi(liability)
        if original_emi is None or liability.first_emi_date is None:
            return {}

        ledger = LiabilityService.run_ledger(
            liability,
            LiabilityService.ordered_payments(liability.payments),
            liability.rate_changes,
        )
        rows = LiabilityService.remaining_schedule(liability, ledger, original_emi)
        by_number = {row["instalment_number"]: row["emi_amount"] for row in rows}

        result = {}
        for value in dates:
            number = count_due(liability.first_emi_date, value)
            if number in by_number:
                result[value] = by_number[number]
        return result

    # -----------------------------
    # Mapping
    # -----------------------------
    @staticmethod
    def map_auto_pay(item: RecurringTransaction, liability: Liability):
        next_amount = None
        if item.next_run_date is not None and item.status != RecurringStatus.COMPLETED:
            next_amount = LiabilityAutoPayService.upcoming_amounts(
                liability,
                [item.next_run_date],
            ).get(item.next_run_date)

        return {
            "recurring_transaction_id": item.id,
            "name": item.name,
            "description": item.description,
            "status": item.status,
            "account_id": item.account_id,
            "account_name": item.account.name if item.account else None,
            "type_id": item.type_id,
            "type_name": item.type.name if item.type else None,
            "category_id": item.category_id,
            "category_name": item.category.name if item.category else None,
            "subcategory_id": item.subcategory_id,
            "subcategory_name": item.subcategory.name if item.subcategory else None,
            "start_date": item.start_date,
            "day_of_month": item.day_of_month,
            "next_run_date": item.next_run_date,
            "last_run_date": item.last_run_date,
            "occurrences_count": item.occurrences_count or 0,
            "next_amount": next_amount,
            "remarks": item.remarks,
        }

    # -----------------------------
    # Turn on / change / turn off
    # -----------------------------
    @staticmethod
    def validate_liability(liability: Liability):
        if liability.status != LiabilityStatus.ACTIVE:
            raise HTTPException(
                status_code=400,
                detail="Liability is closed. Reopen it to turn on auto-pay.",
            )

        if LiabilityService.original_emi(liability) is None or liability.first_emi_date is None:
            raise HTTPException(
                status_code=400,
                detail="Liability has no EMI schedule. Set the tenure or EMI amount.",
            )

        ledger = LiabilityService.run_ledger(
            liability,
            LiabilityService.ordered_payments(liability.payments),
            liability.rate_changes,
        )
        if ledger["outstanding_principal"] <= 0:
            raise HTTPException(
                status_code=400,
                detail="Liability is fully repaid - there is nothing left to auto-pay.",
            )

    @staticmethod
    def start_date(liability: Liability, value: date | None, today: date) -> date:
        """Posting starts on `value` (default today), never before the first EMI."""
        return max(value or today, liability.first_emi_date)

    @staticmethod
    def create(
        db: Session,
        liability: Liability,
        data: LiabilityAutoPayCreate,
        user_id,
        today: date | None = None,
    ):
        today = today or date.today()

        if liability.auto_pay is not None:
            raise HTTPException(
                status_code=400,
                detail="Auto-pay is already on for this liability.",
            )

        LiabilityAutoPayService.validate_liability(liability)
        RecurringTransactionService.validate_master_data(db, data, user_id)

        name = f"{AUTO_PAY_NAME_PREFIX}{liability.name}"[:150]
        if RecurringTransactionService.is_duplicate(db, user_id, name):
            raise HTTPException(
                status_code=400,
                detail=f"Recurring transaction {name} already exists.",
            )

        _, current_emi = LiabilityService.terms_on(liability, today)
        item = RecurringTransaction(
            name=name,
            description=data.description or name,
            # shown on the recurring page - every posting uses the EMI of its date
            amount=-money(current_emi),
            type_id=data.type_id,
            category_id=data.category_id,
            subcategory_id=data.subcategory_id,
            account_id=data.account_id,
            frequency=RecurringFrequency.MONTHLY,
            interval_count=1,
            # same day as the EMIs (month ends clamp the same way)
            day_of_month=liability.first_emi_date.day,
            start_date=LiabilityAutoPayService.start_date(liability, data.start_date, today),
            status=RecurringStatus.ACTIVE,
            occurrences_count=0,
            remarks=data.remarks,
            user_id=user_id,
            liability_id=liability.id,
        )
        item.next_run_date = LiabilityAutoPayService.align_next_run(item, liability)

        db.add(item)
        db.commit()
        return LiabilityAutoPayService.reload(db, liability)

    @staticmethod
    def update(
        db: Session,
        liability: Liability,
        data: LiabilityAutoPayUpdate,
        user_id,
        today: date | None = None,
    ):
        today = today or date.today()
        item = liability.auto_pay
        if item is None:
            return None

        RecurringTransactionService.validate_master_data(db, data, user_id)

        item.account_id = data.account_id
        item.type_id = data.type_id
        item.category_id = data.category_id
        item.subcategory_id = data.subcategory_id
        item.description = data.description or item.name
        item.remarks = data.remarks

        # the start can only move while nothing has been posted
        if data.start_date is not None and not item.occurrences_count and item.last_run_date is None:
            item.start_date = LiabilityAutoPayService.start_date(liability, data.start_date, today)
            if item.status != RecurringStatus.COMPLETED:
                item.next_run_date = LiabilityAutoPayService.align_next_run(item, liability)

        db.commit()
        return LiabilityAutoPayService.reload(db, liability)

    @staticmethod
    def delete_item(db: Session, item: RecurringTransaction):
        """
        Turns the auto-pay off (does not commit). Posted transactions and
        the loan payments recorded with them are kept - only the link to
        the recurring transaction is cleared, same as deleting any
        recurring transaction.
        """
        db.query(Transaction).filter(
            Transaction.recurring_transaction_id == item.id,
        ).update(
            {
                Transaction.recurring_transaction_id: None,
                Transaction.recurring_occurrence_date: None,
            },
            synchronize_session=False,
        )
        db.delete(item)

    @staticmethod
    def delete(db: Session, liability: Liability):
        item = liability.auto_pay
        if item is None:
            return False

        LiabilityAutoPayService.delete_item(db, item)
        db.commit()
        return True

    @staticmethod
    def reload(db: Session, liability: Liability):
        db.expire_all()
        return LiabilityService.map_liability(
            LiabilityService.get_by_id(db, liability.id, liability.user_id)
        )

    # -----------------------------
    # Keeping the auto-pay in step with the loan
    # -----------------------------
    @staticmethod
    def align_next_run(item: RecurringTransaction, liability: Liability, after: date | None = None):
        """
        Next run date after `after` (default: the last run), moved past the
        EMIs that are already paid - the job would skip them anyway, so the
        next run shown is the EMI that will really be posted.
        """
        next_run_date = RecurringTransactionService.calculate_next_run_date(item, after)
        if next_run_date is None or liability.first_emi_date is None:
            return next_run_date

        paid = LiabilityService.run_ledger(
            liability,
            LiabilityService.ordered_payments(liability.payments),
            liability.rate_changes,
        )["emi_paid_count"]
        while next_run_date is not None and count_due(liability.first_emi_date, next_run_date) <= paid:
            next_run_date = RecurringTransactionService.calculate_next_run_date(item, next_run_date)
        return next_run_date

    @staticmethod
    def sync_schedule(item: RecurringTransaction, liability: Liability):
        """The EMI day changed (loan edited) - post on the new day from the next run."""
        day = liability.first_emi_date.day
        if item.day_of_month == day:
            return
        item.day_of_month = day
        if item.status != RecurringStatus.COMPLETED:
            item.next_run_date = LiabilityAutoPayService.align_next_run(item, liability)

    @staticmethod
    def stop(item: RecurringTransaction):
        """Loan closed - nothing more to post."""
        item.status = RecurringStatus.COMPLETED
        item.next_run_date = None

    @staticmethod
    def restart(item: RecurringTransaction, liability: Liability, today: date):
        """
        Loan reopened - post again from today on. EMIs that fell due while
        it was closed are not posted (record them by hand if needed).
        """
        if item.status != RecurringStatus.COMPLETED:
            return
        yesterday = today - timedelta(days=1)
        after = max(item.last_run_date, yesterday) if item.last_run_date else yesterday
        next_run_date = LiabilityAutoPayService.align_next_run(item, liability, after)
        if next_run_date is not None:
            item.status = RecurringStatus.ACTIVE
            item.next_run_date = next_run_date

    # -----------------------------
    # Posting (called by the recurring transaction job)
    # -----------------------------
    @staticmethod
    def post_due_occurrences(
        db: Session,
        item: RecurringTransaction,
        today: date,
        limit: int | None = None,
    ) -> list[Transaction]:
        """
        Adds (does not commit) the transaction and the loan payment of every
        due EMI of the auto-pay `item` up to `today` and moves its schedule
        on. Same contract as RecurringTransactionPostingService.post_due_occurrences.
        """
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

        liability = (
            db.query(Liability)
            .options(
                selectinload(Liability.payments),
                selectinload(Liability.rate_changes),
            )
            .filter(Liability.id == item.liability_id)
            .first()
        )
        if liability is None:
            LiabilityAutoPayService.stop(item)
            return []

        payments = list(LiabilityService.ordered_payments(liability.payments))
        rows = []

        while (
            item.next_run_date is not None
            and item.next_run_date <= today
            and len(rows) < limit
        ):
            ledger = LiabilityAutoPayService.ledger(liability, payments)
            if not LiabilityAutoPayService.is_payable(liability, ledger):
                break

            occurrence_date = item.next_run_date
            number = count_due(liability.first_emi_date, occurrence_date)

            # an EMI already recorded by hand is not paid twice
            if number >= 1 and ledger["emi_paid_count"] < number:
                candidate = {
                    "payment_date": occurrence_date,
                    "payment_type": LiabilityPaymentType.EMI,
                    "amount": LiabilityService.terms_on(liability, occurrence_date)[1],
                    "principal_component": None,
                    "interest_component": None,
                    # the last EMI is just what is left
                    "fit": True,
                }
                ordered = LiabilityService.ordered_payments([*payments, candidate])
                result = LiabilityAutoPayService.ledger(liability, ordered)
                row = result["rows"][next(i for i, x in enumerate(ordered) if x is candidate)]
                if row["skipped"]:
                    break

                amount = row["amount"]
                txn = RecurringTransactionPostingService.build_transaction(item, occurrence_date)
                txn.amount = -amount
                payment = LiabilityPayment(
                    liability_id=liability.id,
                    payment_date=occurrence_date,
                    payment_type=LiabilityPaymentType.EMI,
                    amount=amount,
                    user_id=item.user_id,
                    transaction=txn,
                )
                db.add_all([txn, payment])
                update_account_balance(db, item.account_id, -amount)
                payments.append(payment)
                rows.append(txn)
                item.occurrences_count = (item.occurrences_count or 0) + 1

            item.last_run_date = occurrence_date
            item.next_run_date = RecurringTransactionService.calculate_next_run_date(item)

        if not LiabilityAutoPayService.is_payable(
            liability,
            LiabilityAutoPayService.ledger(liability, payments),
        ) or item.next_run_date is None:
            LiabilityAutoPayService.stop(item)

        # shown on the recurring page - the EMI now in force
        _, current_emi = LiabilityService.terms_on(liability, today)
        item.amount = -money(current_emi)
        return rows


class EmiImportMatcher:
    """
    Bank statement import: finds the debits that are EMIs already recorded -
    posted by the auto-pay or linked to a loan payment by hand - so they are
    not imported twice. Same account, same amount, dates at most
    EMI_IMPORT_MATCH_DAYS apart; every recorded EMI matches one row only.
    """

    def __init__(self, db: Session, user_id):
        self.db = db
        self.user_id = user_id
        self.used = set()

    def candidates(self, txn_date: date, account_id):
        window = timedelta(days=EMI_IMPORT_MATCH_DAYS)
        query = (
            self.db.query(Transaction, LiabilityPayment)
            .join(LiabilityPayment, LiabilityPayment.transaction_id == Transaction.id)
            .options(joinedload(LiabilityPayment.liability))
            .filter(
                Transaction.user_id == self.user_id,
                Transaction.amount < 0,
                Transaction.txn_date >= txn_date - window,
                Transaction.txn_date <= txn_date + window,
            )
        )
        if account_id is not None:
            query = query.filter(Transaction.account_id == account_id)
        return query.all()

    def match(self, txn_date: date, amount, account_id=None):
        """The recorded EMI this bank row is, or None."""
        try:
            amount = money(amount)
        except Exception:
            return None
        if amount >= 0:
            return None

        found = [
            (txn, payment)
            for txn, payment in self.candidates(txn_date, account_id)
            if txn.id not in self.used and money(txn.amount) == amount
        ]
        if not found:
            return None

        txn, payment = min(
            found,
            key=lambda x: (abs((x[0].txn_date - txn_date).days), x[0].txn_date, x[0].id),
        )
        self.used.add(txn.id)
        return {
            "transaction": txn,
            "transaction_id": txn.id,
            "txn_date": txn.txn_date,
            "amount": money(txn.amount),
            "liability_id": payment.liability_id,
            "liability_name": payment.liability.name if payment.liability else "",
            "is_auto_paid": txn.recurring_transaction_id is not None,
        }

    @staticmethod
    def match_rows(db: Session, user_id, account_id, rows):
        """Matches of an import preview (nothing saved)."""
        matcher = EmiImportMatcher(db, user_id)
        matches = []
        for index, row in enumerate(rows):
            found = matcher.match(row.txn_date, row.amount, account_id)
            if found:
                found.pop("transaction")
                matches.append({"index": index, **found})
        return {"matches": matches}
