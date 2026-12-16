from datetime import date

from fastapi import HTTPException
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.constants.budget import BudgetStatus
from app.models.budget import Budget, BudgetItem
from app.models.models import Category, SubCategory
from app.schemas.budget import (
    BudgetCreate,
    BudgetStatusUpdate,
    BudgetUpdate,
)
from app.services.budget_report_service import BudgetReportService
from app.utils.budget_calculator import money


class BudgetService:

    # -----------------------------
    # Mapping / derived values
    # -----------------------------
    @staticmethod
    def map_budget_item(item: BudgetItem):
        return {
            "id": item.id,
            "category_id": item.category_id,
            "subcategory_id": item.subcategory_id,
            "amount": item.amount,
            "remarks": item.remarks,
            "category_name": item.category.name if item.category else None,
            "subcategory_name": item.subcategory.name if item.subcategory else None,
        }

    @staticmethod
    def map_budget(
        db: Session,
        budget: Budget,
        today: date | None = None,
    ):
        items = BudgetReportService.ordered_items(budget)
        total_planned = money(sum((item.amount for item in items), 0))

        planned_savings = None
        if budget.expected_income is not None:
            planned_savings = money(budget.expected_income - total_planned)

        return {
            "id": budget.id,
            "name": budget.name,
            "period_type": budget.period_type,
            "start_date": budget.start_date,
            "end_date": budget.end_date,
            "expected_income": budget.expected_income,
            "alert_percentage": budget.alert_percentage,
            "status": budget.status,
            "remarks": budget.remarks,
            "user_id": budget.user_id,
            "created_at": budget.created_at,
            "updated_at": budget.updated_at,
            "items": [BudgetService.map_budget_item(item) for item in items],
            "items_count": len(items),
            "total_planned": total_planned,
            "planned_savings": planned_savings,
            "current_period": BudgetReportService.get_current_period(
                db,
                budget,
                today,
            ),
        }

    # -----------------------------
    # Validation helpers
    # -----------------------------
    @staticmethod
    def validate_master_data(db: Session, data, user_id):
        """
        Every category must be visible to the user and every sub category
        must belong to the category of its line.
        """
        category_ids = {item.category_id for item in data.items}
        found = {
            row.id
            for row in db.query(Category.id)
            .filter(
                Category.id.in_(category_ids),
                or_(
                    Category.user_id == user_id,
                    Category.user_id == None,  # noqa: E711
                ),
            )
            .all()
        }
        if found != category_ids:
            raise HTTPException(
                status_code=400,
                detail="Category not found.",
            )

        subcategory_ids = {
            item.subcategory_id
            for item in data.items
            if item.subcategory_id is not None
        }
        if not subcategory_ids:
            return

        subcategory_categories = {
            row.id: row.category_id
            for row in db.query(SubCategory.id, SubCategory.category_id)
            .filter(SubCategory.id.in_(subcategory_ids))
            .all()
        }
        for item in data.items:
            if item.subcategory_id is None:
                continue
            if subcategory_categories.get(item.subcategory_id) != item.category_id:
                raise HTTPException(
                    status_code=400,
                    detail="Sub category does not belong to the selected category.",
                )

    @staticmethod
    def is_duplicate(
        db: Session,
        user_id,
        name,
        budget_id=None,
    ):
        # exact, case-insensitive match (ilike would treat % and _ as wildcards)
        query = db.query(Budget).filter(
            Budget.user_id == user_id,
            func.lower(Budget.name) == name.lower(),
        )

        if budget_id:
            query = query.filter(Budget.id != budget_id)

        return query.first()

    @staticmethod
    def validate(db: Session, data, user_id, budget_id=None):
        BudgetService.validate_master_data(db, data, user_id)

        if BudgetService.is_duplicate(
            db,
            user_id,
            data.name,
            budget_id,
        ):
            raise HTTPException(
                status_code=400,
                detail=f"Budget {data.name} already exists.",
            )

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def base_query(db: Session, user_id):
        return (
            db.query(Budget)
            .options(
                selectinload(Budget.items).joinedload(BudgetItem.category),
                selectinload(Budget.items).joinedload(BudgetItem.subcategory),
            )
            .filter(Budget.user_id == user_id)
        )

    @staticmethod
    def apply_filters(
        query,
        status=None,
        period_type=None,
        search=None,
    ):
        if status:
            query = query.filter(Budget.status == status)

        if period_type:
            query = query.filter(Budget.period_type == period_type)

        if search:
            search = f"%{search}%"
            query = query.filter(
                (Budget.name.ilike(search))
                | (Budget.remarks.ilike(search))
            )

        return query

    @staticmethod
    def get_all(
        db: Session,
        user_id,
        status=None,
        period_type=None,
        search=None,
        today: date | None = None,
    ):
        query = BudgetService.apply_filters(
            BudgetService.base_query(db, user_id),
            status,
            period_type,
            search,
        )

        # active budgets first, latest start first
        items = query.order_by(
            case((Budget.status == BudgetStatus.ACTIVE, 0), else_=1),
            Budget.start_date.desc(),
            Budget.name,
        ).all()

        return [
            BudgetService.map_budget(db, item, today)
            for item in items
        ]

    @staticmethod
    def get_by_id(db: Session, budget_id, user_id):
        return (
            BudgetService.base_query(db, user_id)
            .filter(Budget.id == budget_id)
            .first()
        )

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def build_item(data_item):
        return BudgetItem(**data_item.model_dump())

    @staticmethod
    def create(
        db: Session,
        data: BudgetCreate,
        user_id,
    ):
        BudgetService.validate(db, data, user_id)

        payload = data.model_dump(exclude={"items"})
        budget = Budget(
            **payload,
            status=BudgetStatus.ACTIVE,
            user_id=user_id,
        )
        budget.items = [BudgetService.build_item(item) for item in data.items]

        db.add(budget)
        db.commit()
        return BudgetService.map_budget(
            db,
            BudgetService.get_by_id(db, budget.id, user_id),
        )

    @staticmethod
    def sync_items(budget: Budget, data_items):
        """
        Lines are matched on category / sub category: matched lines are
        updated in place (ids stay the same), new lines are added and
        lines no longer sent are removed.
        """
        existing = {
            (item.category_id, item.subcategory_id): item
            for item in budget.items
        }

        items = []
        for data_item in data_items:
            item = existing.pop((data_item.category_id, data_item.subcategory_id), None)
            if item is None:
                item = BudgetService.build_item(data_item)
            else:
                item.amount = data_item.amount
                item.remarks = data_item.remarks
            items.append(item)

        # delete-orphan removes the lines that were not sent
        budget.items = items

    @staticmethod
    def update(
        db: Session,
        budget_id,
        data: BudgetUpdate,
        user_id,
    ):
        budget = BudgetService.get_by_id(db, budget_id, user_id)
        if not budget:
            return None

        BudgetService.validate(db, data, user_id, budget_id)

        for key, value in data.model_dump(exclude={"items"}).items():
            setattr(budget, key, value)

        BudgetService.sync_items(budget, data.items)

        db.commit()
        return BudgetService.map_budget(
            db,
            BudgetService.get_by_id(db, budget_id, user_id),
        )

    @staticmethod
    def update_status(
        db: Session,
        budget_id,
        data: BudgetStatusUpdate,
        user_id,
    ):
        budget = BudgetService.get_by_id(db, budget_id, user_id)
        if not budget:
            return None

        budget.status = data.status

        db.commit()
        db.refresh(budget)
        return BudgetService.map_budget(db, budget)

    @staticmethod
    def delete(db: Session, budget_id, user_id):
        budget = BudgetService.get_by_id(db, budget_id, user_id)
        if not budget:
            return False

        # Only the plan is removed - transactions are never touched
        db.delete(budget)
        db.commit()
        return True
