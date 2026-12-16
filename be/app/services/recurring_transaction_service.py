from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.constants.recurring_transaction import RecurringStatus
from app.models.models import Account, Category, SubCategory, Transaction, Type
from app.models.recurring_transaction import RecurringTransaction
from app.schemas.recurring_transaction import (
    RecurringSchedulePreviewRequest,
    RecurringTransactionCreate,
    RecurringTransactionStatusUpdate,
    RecurringTransactionUpdate,
)
from app.utils.recurring_schedule import (
    get_next_occurrence,
    get_occurrences,
)


class RecurringTransactionService:

    # -----------------------------
    # Mapping / derived values
    # -----------------------------
    @staticmethod
    def map_recurring_transaction(item: RecurringTransaction):
        remaining = None
        if item.max_occurrences is not None:
            remaining = max(
                item.max_occurrences - (item.occurrences_count or 0),
                0,
            )

        liability = item.liability if item.liability_id else None

        return {
            "id": item.id,
            "name": item.name,
            "description": item.description,
            "amount": item.amount,
            # EMI auto-pay of a loan
            "liability_id": item.liability_id,
            "liability_name": liability.name if liability else None,
            "type_id": item.type_id,
            "category_id": item.category_id,
            "subcategory_id": item.subcategory_id,
            "account_id": item.account_id,
            "frequency": item.frequency,
            "interval_count": item.interval_count,
            "day_of_month": item.day_of_month,
            "day_of_week": item.day_of_week,
            "start_date": item.start_date,
            "end_date": item.end_date,
            "max_occurrences": item.max_occurrences,
            "status": item.status,
            "next_run_date": item.next_run_date,
            "last_run_date": item.last_run_date,
            "occurrences_count": item.occurrences_count or 0,
            "remarks": item.remarks,
            "user_id": item.user_id,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "type_name": item.type.name if item.type else None,
            "category_name": item.category.name if item.category else None,
            "subcategory_name": item.subcategory.name if item.subcategory else None,
            "account_name": item.account.name if item.account else None,
            "remaining_occurrences": remaining,
        }

    # -----------------------------
    # Schedule helpers
    # -----------------------------
    @staticmethod
    def schedule_args(item):
        """Schedule settings of a model / schema as keyword arguments."""
        return {
            "start_date": item.start_date,
            "frequency": item.frequency,
            "interval_count": item.interval_count,
            "day_of_month": item.day_of_month,
            "day_of_week": item.day_of_week,
            "end_date": item.end_date,
        }

    @staticmethod
    def calculate_next_run_date(item: RecurringTransaction, after=None):
        """
        Next due date strictly after `after` (defaults to the last run date,
        so an occurrence is never posted twice). None when the schedule has
        ended - end date passed or all occurrences already posted.
        """
        if (
            item.max_occurrences is not None
            and (item.occurrences_count or 0) >= item.max_occurrences
        ):
            return None

        return get_next_occurrence(
            **RecurringTransactionService.schedule_args(item),
            after=after if after is not None else item.last_run_date,
        )

    @staticmethod
    def preview(data: RecurringSchedulePreviewRequest):
        limit = data.count
        if data.max_occurrences is not None:
            limit = min(
                limit,
                max(data.max_occurrences - data.occurrences_count, 0),
            )

        dates = get_occurrences(
            **RecurringTransactionService.schedule_args(data),
            after=data.after,
            limit=limit,
        )
        return {
            "next_run_date": dates[0] if dates else None,
            "dates": dates,
        }

    # -----------------------------
    # Validation helpers
    # -----------------------------
    @staticmethod
    def validate_master_data(db: Session, data, user_id):
        """
        Type / category / sub category / account must exist, be visible to
        the user and be consistent with each other.
        """
        account = (
            db.query(Account)
            .filter(
                Account.id == data.account_id,
                Account.user_id == user_id,
            )
            .first()
        )
        if not account:
            raise HTTPException(
                status_code=400,
                detail="Account not found.",
            )

        txn_type = (
            db.query(Type)
            .filter(
                Type.id == data.type_id,
                or_(
                    Type.is_system == True,  # noqa: E712
                    Type.user_id == user_id,
                ),
            )
            .first()
        )
        if not txn_type:
            raise HTTPException(
                status_code=400,
                detail="Type not found.",
            )

        category = (
            db.query(Category)
            .filter(
                Category.id == data.category_id,
                or_(
                    Category.user_id == user_id,
                    Category.user_id == None,  # noqa: E711
                ),
            )
            .first()
        )
        if not category:
            raise HTTPException(
                status_code=400,
                detail="Category not found.",
            )
        if category.type_id is not None and category.type_id != data.type_id:
            raise HTTPException(
                status_code=400,
                detail="Category does not belong to the selected type.",
            )

        if data.subcategory_id is not None:
            subcategory = (
                db.query(SubCategory)
                .filter(
                    SubCategory.id == data.subcategory_id,
                    SubCategory.category_id == data.category_id,
                )
                .first()
            )
            if not subcategory:
                raise HTTPException(
                    status_code=400,
                    detail="Sub category does not belong to the selected category.",
                )

    @staticmethod
    def is_duplicate(
        db: Session,
        user_id,
        name,
        recurring_id=None,
    ):
        query = db.query(RecurringTransaction).filter(
            RecurringTransaction.user_id == user_id,
            RecurringTransaction.name.ilike(name),
        )

        if recurring_id:
            query = query.filter(RecurringTransaction.id != recurring_id)

        return query.first()

    @staticmethod
    def validate(db: Session, data, user_id, recurring_id=None):
        RecurringTransactionService.validate_master_data(db, data, user_id)

        if RecurringTransactionService.is_duplicate(
            db,
            user_id,
            data.name,
            recurring_id,
        ):
            raise HTTPException(
                status_code=400,
                detail=f"Recurring transaction {data.name} already exists.",
            )

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def base_query(db: Session, user_id):
        return (
            db.query(RecurringTransaction)
            .options(
                joinedload(RecurringTransaction.type),
                joinedload(RecurringTransaction.category),
                joinedload(RecurringTransaction.subcategory),
                joinedload(RecurringTransaction.account),
                joinedload(RecurringTransaction.liability),
            )
            .filter(RecurringTransaction.user_id == user_id)
        )

    @staticmethod
    def apply_filters(
        query,
        status=None,
        frequency=None,
        account_id=None,
        type_id=None,
        category_id=None,
        search=None,
    ):
        if status:
            query = query.filter(RecurringTransaction.status == status)

        if frequency:
            query = query.filter(RecurringTransaction.frequency == frequency)

        if account_id:
            query = query.filter(RecurringTransaction.account_id == account_id)

        if type_id:
            query = query.filter(RecurringTransaction.type_id == type_id)

        if category_id:
            query = query.filter(RecurringTransaction.category_id == category_id)

        if search:
            search = f"%{search}%"
            query = query.filter(
                (RecurringTransaction.name.ilike(search))
                | (RecurringTransaction.description.ilike(search))
            )

        return query

    @staticmethod
    def get_all(
        db: Session,
        user_id,
        status=None,
        frequency=None,
        account_id=None,
        type_id=None,
        category_id=None,
        search=None,
    ):
        query = RecurringTransactionService.apply_filters(
            RecurringTransactionService.base_query(db, user_id),
            status,
            frequency,
            account_id,
            type_id,
            category_id,
            search,
        )

        # soonest due first, ended schedules (no next run date) last
        items = query.order_by(
            RecurringTransaction.next_run_date.is_(None),
            RecurringTransaction.next_run_date,
            RecurringTransaction.name,
        ).all()

        return [
            RecurringTransactionService.map_recurring_transaction(item)
            for item in items
        ]

    @staticmethod
    def get_by_id(db: Session, recurring_id, user_id):
        return (
            RecurringTransactionService.base_query(db, user_id)
            .filter(RecurringTransaction.id == recurring_id)
            .first()
        )

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(
        db: Session,
        data: RecurringTransactionCreate,
        user_id,
    ):
        RecurringTransactionService.validate(db, data, user_id)

        item = RecurringTransaction(
            **data.model_dump(),
            status=RecurringStatus.ACTIVE,
            occurrences_count=0,
            user_id=user_id,
        )

        item.next_run_date = RecurringTransactionService.calculate_next_run_date(item)
        if not item.next_run_date:
            raise HTTPException(
                status_code=400,
                detail="No occurrence falls between the start date and end date.",
            )

        db.add(item)
        db.commit()
        db.refresh(item)
        return RecurringTransactionService.map_recurring_transaction(item)

    @staticmethod
    def update(
        db: Session,
        recurring_id,
        data: RecurringTransactionUpdate,
        user_id,
    ):
        item = RecurringTransactionService.get_by_id(db, recurring_id, user_id)
        if not item:
            return None

        if item.liability_id is not None:
            raise HTTPException(
                status_code=400,
                detail="This recurring transaction is the EMI auto-pay of a loan - change it from the loan.",
            )

        RecurringTransactionService.validate(db, data, user_id, recurring_id)

        for key, value in data.model_dump().items():
            setattr(item, key, value)

        # Schedule may have changed - continue after the last posted
        # occurrence so nothing is posted twice.
        item.next_run_date = RecurringTransactionService.calculate_next_run_date(item)

        if not item.next_run_date:
            item.status = RecurringStatus.COMPLETED
        elif item.status == RecurringStatus.COMPLETED:
            # end date / occurrences were extended
            item.status = RecurringStatus.ACTIVE

        db.commit()
        db.refresh(item)
        return RecurringTransactionService.map_recurring_transaction(item)

    @staticmethod
    def update_status(
        db: Session,
        recurring_id,
        data: RecurringTransactionStatusUpdate,
        user_id,
        today: date | None = None,
    ):
        item = RecurringTransactionService.get_by_id(db, recurring_id, user_id)
        if not item:
            return None

        if data.status == RecurringStatus.PAUSED:
            if item.status == RecurringStatus.COMPLETED:
                raise HTTPException(
                    status_code=400,
                    detail="A completed recurring transaction cannot be paused.",
                )
            item.status = RecurringStatus.PAUSED

        elif item.status != RecurringStatus.ACTIVE:
            after = item.last_run_date

            if data.skip_missed and item.status == RecurringStatus.PAUSED:
                # continue from today - dates missed while paused are skipped
                yesterday = (today or date.today()) - timedelta(days=1)
                after = max(after, yesterday) if after else yesterday

            next_run_date = RecurringTransactionService.calculate_next_run_date(
                item,
                after,
            )
            if not next_run_date:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Recurring schedule has ended. Extend the end date "
                        "or number of occurrences to resume."
                    ),
                )

            item.status = RecurringStatus.ACTIVE
            item.next_run_date = next_run_date

        db.commit()
        db.refresh(item)
        return RecurringTransactionService.map_recurring_transaction(item)

    @staticmethod
    def delete(db: Session, recurring_id, user_id):
        item = RecurringTransactionService.get_by_id(db, recurring_id, user_id)
        if not item:
            return False

        # Transactions already posted are kept (they are real money
        # movements) - only the link to the recurring transaction is cleared.
        db.query(Transaction).filter(
            Transaction.recurring_transaction_id == item.id,
            Transaction.user_id == user_id,
        ).update(
            {
                Transaction.recurring_transaction_id: None,
                Transaction.recurring_occurrence_date: None,
            },
            synchronize_session=False,
        )

        db.delete(item)
        db.commit()
        return True
