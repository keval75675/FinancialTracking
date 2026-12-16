from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.constants.budget import BudgetPeriodType
from app.models.budget import Budget
from app.models.models import Category, SubCategory, Transaction
from app.utils.budget_calculator import (
    calculate_budget,
    calculate_period_progress,
    money,
)
from app.utils.budget_period import (
    get_period,
    get_period_for_date,
    months_per_period,
    period_label,
    previous_full_months,
)


class BudgetReportService:
    """
    Budget vs actual. Nothing here is stored - actual spending is always
    read from transactions, so edited / split / deleted transactions are
    reflected immediately.
    """

    # -----------------------------
    # Items
    # -----------------------------
    @staticmethod
    def ordered_items(budget: Budget):
        """Budget items by category name, then sub category name."""
        return sorted(
            budget.items,
            key=lambda x: (
                (x.category.name if x.category else "").lower(),
                x.subcategory_id is not None,
                (x.subcategory.name if x.subcategory else "").lower(),
            ),
        )

    # -----------------------------
    # Actuals (read from transactions)
    # -----------------------------
    @staticmethod
    def get_period_actuals(
        db: Session,
        user_id,
        start_date: date,
        end_date: date,
    ):
        """
        Net transaction amount per (category, sub category) in the range,
        and the keys whose category is included in reports.
        """
        rows = (
            db.query(
                Transaction.category_id,
                Transaction.subcategory_id,
                Category.include_in_reports,
                func.sum(Transaction.amount).label("amount"),
            )
            .join(Category, Transaction.category_id == Category.id)
            .filter(
                Transaction.user_id == user_id,
                Transaction.txn_date >= start_date,
                Transaction.txn_date <= end_date,
            )
            .group_by(
                Transaction.category_id,
                Transaction.subcategory_id,
                Category.include_in_reports,
            )
            .all()
        )

        actuals = {}
        reportable_keys = set()
        for row in rows:
            key = (row.category_id, row.subcategory_id)
            actuals[key] = money(row.amount or 0)
            if row.include_in_reports:
                reportable_keys.add(key)
        return actuals, reportable_keys

    # -----------------------------
    # Periods
    # -----------------------------
    @staticmethod
    def build_period(budget: Budget, index: int, today: date):
        first, last = get_period(
            budget.start_date,
            budget.period_type,
            index,
            budget.end_date,
        )
        return {
            "index": index,
            "start_date": first,
            "end_date": last,
            "label": period_label(first, last),
            **calculate_period_progress(first, last, today),
        }

    @staticmethod
    def has_next(budget: Budget, period: dict):
        return budget.end_date is None or period["end_date"] < budget.end_date

    @staticmethod
    def resolve_period_index(budget: Budget, as_of: date | None, today: date):
        """
        Period containing `as_of`. Without `as_of`: the current period, or
        the first / last period when the budget has not started / has ended.
        """
        if as_of is None:
            as_of = max(today, budget.start_date)
            if budget.end_date is not None:
                as_of = min(as_of, budget.end_date)

        if as_of < budget.start_date:
            raise HTTPException(
                status_code=400,
                detail="Date is before the budget start date.",
            )
        if budget.end_date is not None and as_of > budget.end_date:
            raise HTTPException(
                status_code=400,
                detail="Date is after the budget end date.",
            )

        index, _, _ = get_period_for_date(
            budget.start_date,
            budget.period_type,
            as_of,
            budget.end_date,
        )
        return index

    @staticmethod
    def calculate_period(
        db: Session,
        budget: Budget,
        index: int,
        today: date,
    ):
        """Period details + budget vs actual totals and item rows."""
        period = BudgetReportService.build_period(budget, index, today)
        actuals, reportable_keys = BudgetReportService.get_period_actuals(
            db,
            budget.user_id,
            period["start_date"],
            period["end_date"],
        )
        items = BudgetReportService.ordered_items(budget)
        result = calculate_budget(
            items,
            actuals,
            reportable_keys,
            budget.alert_percentage,
            budget.expected_income,
            period["days_elapsed"],
            period["total_days"],
        )
        return period, items, result

    @staticmethod
    def period_summary(
        db: Session,
        budget: Budget,
        index: int,
        today: date,
    ):
        period, _, result = BudgetReportService.calculate_period(
            db,
            budget,
            index,
            today,
        )
        result.pop("items")
        return {
            **result,
            "period": period,
        }

    @staticmethod
    def get_current_period(
        db: Session,
        budget: Budget,
        today: date | None = None,
    ):
        """Summary of the period containing today, None outside the budget."""
        today = today or date.today()
        found = get_period_for_date(
            budget.start_date,
            budget.period_type,
            today,
            budget.end_date,
        )
        if not found:
            return None
        return BudgetReportService.period_summary(db, budget, found[0], today)

    # -----------------------------
    # Report (one period)
    # -----------------------------
    @staticmethod
    def get_report(
        db: Session,
        budget: Budget,
        as_of: date | None = None,
        today: date | None = None,
    ):
        today = today or date.today()
        index = BudgetReportService.resolve_period_index(budget, as_of, today)
        period, items, result = BudgetReportService.calculate_period(
            db,
            budget,
            index,
            today,
        )

        rows = []
        for item, row in zip(items, result.pop("items")):
            rows.append({
                "id": item.id,
                "category_id": item.category_id,
                "category_name": item.category.name if item.category else None,
                "subcategory_id": item.subcategory_id,
                "subcategory_name": item.subcategory.name if item.subcategory else None,
                "remarks": item.remarks,
                **row,
            })

        return {
            **result,
            "budget_id": budget.id,
            "budget_name": budget.name,
            "period_type": budget.period_type,
            "alert_percentage": budget.alert_percentage,
            "period": period,
            "has_previous": index > 0,
            "has_next": BudgetReportService.has_next(budget, period),
            "items": rows,
        }

    # -----------------------------
    # History (last N periods)
    # -----------------------------
    @staticmethod
    def get_history(
        db: Session,
        budget: Budget,
        count: int,
        as_of: date | None = None,
        today: date | None = None,
    ):
        """Totals of the last `count` periods up to the period of `as_of`, oldest first."""
        today = today or date.today()
        last_index = BudgetReportService.resolve_period_index(budget, as_of, today)
        first_index = max(last_index - count + 1, 0)

        return {
            "budget_id": budget.id,
            "budget_name": budget.name,
            "period_type": budget.period_type,
            "periods": [
                BudgetReportService.period_summary(db, budget, index, today)
                for index in range(first_index, last_index + 1)
            ],
        }

    # -----------------------------
    # Suggestions (average past spending)
    # -----------------------------
    @staticmethod
    def get_suggestions(
        db: Session,
        user_id,
        months: int,
        period_type: str = BudgetPeriodType.MONTHLY,
        as_of: date | None = None,
    ):
        """
        Average net spending per budget period of every category (and its
        sub categories) over the last `months` complete months - a starting
        point for the planned amounts. Only categories included in reports
        with money going out are suggested.
        """
        if period_type not in BudgetPeriodType.ALL:
            raise HTTPException(
                status_code=400,
                detail=f"period_type must be one of {BudgetPeriodType.ALL}",
            )

        start_date, end_date = previous_full_months(as_of or date.today(), months)
        actuals, reportable_keys = BudgetReportService.get_period_actuals(
            db,
            user_id,
            start_date,
            end_date,
        )

        factor = Decimal(months_per_period(period_type)) / Decimal(months)

        def suggested(total):
            return money(total * factor)

        # net spending per category and per sub category
        categories = {}
        for key in reportable_keys:
            category_id, subcategory_id = key
            group = categories.setdefault(category_id, {"net": Decimal("0"), "subs": {}})
            group["net"] += actuals[key]
            group["subs"][subcategory_id] = actuals[key]

        category_names = {
            row.id: row.name
            for row in db.query(Category.id, Category.name)
            .filter(Category.id.in_(list(categories)))
            .all()
        } if categories else {}

        subcategory_ids = [
            subcategory_id
            for group in categories.values()
            for subcategory_id in group["subs"]
            if subcategory_id is not None
        ]
        subcategory_names = {
            row.id: row.name
            for row in db.query(SubCategory.id, SubCategory.name)
            .filter(SubCategory.id.in_(subcategory_ids))
            .all()
        } if subcategory_ids else {}

        result = []
        for category_id, group in categories.items():
            total_spent = money(-group["net"])
            if total_spent <= 0:
                continue

            subcategories = []
            for subcategory_id, net in group["subs"].items():
                sub_spent = money(-net)
                if sub_spent <= 0:
                    continue
                subcategories.append({
                    "subcategory_id": subcategory_id,
                    "subcategory_name": subcategory_names.get(subcategory_id),
                    "total_spent": sub_spent,
                    "suggested_amount": suggested(sub_spent),
                })
            subcategories.sort(key=lambda x: (-x["total_spent"], (x["subcategory_name"] or "").lower()))

            result.append({
                "category_id": category_id,
                "category_name": category_names.get(category_id),
                "total_spent": total_spent,
                "suggested_amount": suggested(total_spent),
                "subcategories": subcategories,
            })

        # biggest spending first
        result.sort(key=lambda x: (-x["total_spent"], (x["category_name"] or "").lower()))

        return {
            "start_date": start_date,
            "end_date": end_date,
            "months": months,
            "period_type": period_type,
            "categories": result,
        }
