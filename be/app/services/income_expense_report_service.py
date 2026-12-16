import math
from datetime import date

from fastapi import HTTPException
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload

from app.constants.financial_overview import (
    DEFAULT_FINANCIAL_YEAR_START_MONTH,
    DEFAULT_PAGE_SIZE,
    TOP_TRANSACTIONS_LIMIT,
    CashFlowType,
    CompareMode,
    Granularity,
    ReportPeriod,
    SortOrder,
    TransactionSort,
)
from app.models.models import Account, Category, SubCategory, Transaction, User
from app.utils.income_expense_calculator import (
    build_account_breakdown,
    build_breakdown,
    build_matrix,
    build_trend,
    money,
    summarize,
)
from app.utils.report_period import (
    build_buckets,
    comparison_range,
    count_months,
    describe_range,
    elapsed_range,
    resolve_granularity,
    resolve_period,
)


class IncomeExpenseReportService:
    """
    Income / expense analysis of the financial overview. Nothing is
    stored - everything is read from transactions for the requested range.

    Same rules as the dashboard:
    - income = positive amounts, expense = negative amounts
    - transactions without a category are not included
    - categories excluded from reports are left out unless
      include_in_reports is set
    """

    # -----------------------------
    # User settings
    # -----------------------------
    @staticmethod
    def get_financial_year_start_month(db: Session, user_id) -> int:
        value = (
            db.query(User.financial_year_start_month)
            .filter(User.id == user_id)
            .scalar()
        )
        if value is None or not 1 <= int(value) <= 12:
            return DEFAULT_FINANCIAL_YEAR_START_MONTH
        return int(value)

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def apply_filters(
        query,
        user_id,
        start_date: date,
        end_date: date,
        account_id=None,
        include_in_reports: bool = False,
    ):
        """`query` must join Category (an inner join - uncategorized transactions are left out)."""
        query = query.filter(
            Transaction.user_id == user_id,
            Transaction.txn_date >= start_date,
            Transaction.txn_date <= end_date,
        )

        if not include_in_reports:
            query = query.filter(Category.include_in_reports == True)  # noqa: E712

        if account_id:
            query = query.filter(Transaction.account_id == account_id)

        return query

    @staticmethod
    def load_rows(
        db: Session,
        user_id,
        start_date: date,
        end_date: date,
        account_id=None,
        include_in_reports: bool = False,
    ) -> list[dict]:
        """
        Transaction totals per (date, account, category, sub category) -
        the input of app/utils/income_expense_calculator.py.
        """
        income = case((Transaction.amount > 0, Transaction.amount), else_=0)
        expense = case((Transaction.amount < 0, -Transaction.amount), else_=0)
        income_count = case((Transaction.amount > 0, 1), else_=0)
        expense_count = case((Transaction.amount < 0, 1), else_=0)

        query = (
            db.query(
                Transaction.txn_date,
                Transaction.account_id,
                Account.name.label("account_name"),
                Transaction.category_id,
                Category.name.label("category_name"),
                Transaction.subcategory_id,
                SubCategory.name.label("subcategory_name"),
                func.sum(income).label("income"),
                func.sum(expense).label("expense"),
                func.sum(income_count).label("income_count"),
                func.sum(expense_count).label("expense_count"),
            )
            .join(Category, Transaction.category_id == Category.id)
            .outerjoin(SubCategory, Transaction.subcategory_id == SubCategory.id)
            .outerjoin(Account, Transaction.account_id == Account.id)
        )
        query = IncomeExpenseReportService.apply_filters(
            query,
            user_id,
            start_date,
            end_date,
            account_id,
            include_in_reports,
        )

        rows = query.group_by(
            Transaction.txn_date,
            Transaction.account_id,
            Account.name,
            Transaction.category_id,
            Category.name,
            Transaction.subcategory_id,
            SubCategory.name,
        ).all()

        return [
            {
                "txn_date": row.txn_date,
                "account_id": row.account_id,
                "account_name": row.account_name,
                "category_id": row.category_id,
                "category_name": row.category_name,
                "subcategory_id": row.subcategory_id,
                "subcategory_name": row.subcategory_name,
                "income": money(row.income or 0),
                "expense": money(row.expense or 0),
                "income_count": int(row.income_count or 0),
                "expense_count": int(row.expense_count or 0),
            }
            for row in rows
        ]

    @staticmethod
    def transactions_query(
        db: Session,
        user_id,
        start_date: date,
        end_date: date,
        flow: str,
        category_id=None,
        subcategory_id=None,
        without_subcategory: bool = False,
        account_id=None,
        include_in_reports: bool = False,
    ):
        """The transactions behind a total of the report (same filters)."""
        query = (
            db.query(Transaction)
            .join(Category, Transaction.category_id == Category.id)
            .options(
                joinedload(Transaction.category),
                joinedload(Transaction.subcategory),
                joinedload(Transaction.account),
            )
        )
        query = IncomeExpenseReportService.apply_filters(
            query,
            user_id,
            start_date,
            end_date,
            account_id,
            include_in_reports,
        )

        if flow == CashFlowType.INCOME:
            query = query.filter(Transaction.amount > 0)
        else:
            query = query.filter(Transaction.amount < 0)

        if category_id:
            query = query.filter(Transaction.category_id == category_id)

        if without_subcategory:
            query = query.filter(Transaction.subcategory_id.is_(None))
        elif subcategory_id:
            query = query.filter(Transaction.subcategory_id == subcategory_id)

        return query

    @staticmethod
    def map_transaction(txn: Transaction):
        return {
            "id": txn.id,
            "txn_date": txn.txn_date,
            "description": txn.description,
            # always positive - the flow tells income from expense
            "amount": money(abs(txn.amount)),
            "category_id": txn.category_id,
            "category_name": txn.category.name if txn.category else None,
            "subcategory_id": txn.subcategory_id,
            "subcategory_name": txn.subcategory.name if txn.subcategory else None,
            "account_id": txn.account_id,
            "account_name": txn.account.name if txn.account else None,
            "split_group_id": txn.split_group_id,
        }

    @staticmethod
    def order_transactions(query, sort_by: str, sort_order: str):
        size = func.abs(Transaction.amount)
        column = size if sort_by == TransactionSort.AMOUNT else Transaction.txn_date
        if sort_order == SortOrder.ASC:
            return query.order_by(column.asc(), Transaction.id.asc())
        return query.order_by(column.desc(), Transaction.id.desc())

    # -----------------------------
    # Period
    # -----------------------------
    @staticmethod
    def resolve_ranges(
        period: str,
        compare: str,
        today: date,
        start_month: int,
        from_date: date | None = None,
        to_date: date | None = None,
    ):
        """(first, last) of the period and of the compared period (None) - 400 when invalid."""
        try:
            first, last = resolve_period(period, today, start_month, from_date, to_date)
            compared = comparison_range(period, compare, first, last)
        except ValueError as error:
            raise HTTPException(
                status_code=400,
                detail=str(error),
            )
        return (first, last), compared

    @staticmethod
    def summarize_range(rows, first: date, last: date, today: date):
        return summarize(rows, count_months(*elapsed_range(first, last, today)))

    # -----------------------------
    # Summary (overview cash flow)
    # -----------------------------
    @staticmethod
    def get_summary(
        db: Session,
        user_id,
        period: str,
        compare: str = CompareMode.PREVIOUS_PERIOD,
        today: date | None = None,
        start_month: int | None = None,
    ):
        """Totals of a preset period and of the compared period (all accounts)."""
        today = today or date.today()
        if start_month is None:
            start_month = IncomeExpenseReportService.get_financial_year_start_month(db, user_id)

        (first, last), compared = IncomeExpenseReportService.resolve_ranges(
            period,
            compare,
            today,
            start_month,
        )

        def totals(start_date, end_date):
            rows = IncomeExpenseReportService.load_rows(db, user_id, start_date, end_date)
            return IncomeExpenseReportService.summarize_range(rows, start_date, end_date, today)

        return {
            "period": period,
            "start_date": first,
            "end_date": last,
            "label": describe_range(first, last),
            "compare_start_date": compared[0] if compared else None,
            "compare_end_date": compared[1] if compared else None,
            "summary": totals(first, last),
            "comparison": totals(*compared) if compared else None,
        }

    # -----------------------------
    # Report
    # -----------------------------
    @staticmethod
    def get_report(
        db: Session,
        user_id,
        period: str = ReportPeriod.FY_TO_DATE,
        from_date: date | None = None,
        to_date: date | None = None,
        compare: str = CompareMode.PREVIOUS_PERIOD,
        granularity: str = Granularity.AUTO,
        account_id=None,
        include_in_reports: bool = False,
        today: date | None = None,
    ):
        """
        Income / expense of the period: summary, trend, category breakdown,
        category x period table, accounts and the biggest expenses - and
        the totals of the compared period.
        """
        today = today or date.today()
        start_month = IncomeExpenseReportService.get_financial_year_start_month(db, user_id)

        (first, last), compared = IncomeExpenseReportService.resolve_ranges(
            period,
            compare,
            today,
            start_month,
            from_date,
            to_date,
        )

        try:
            resolved = resolve_granularity(granularity, first, last)
            buckets = build_buckets(first, last, resolved, start_month)
            # a table with a column per day is too wide - days are shown as weeks
            matrix_granularity = Granularity.WEEK if resolved == Granularity.DAY else resolved
            matrix_buckets = (
                buckets
                if matrix_granularity == resolved
                else build_buckets(first, last, matrix_granularity, start_month)
            )
        except ValueError as error:
            raise HTTPException(
                status_code=400,
                detail=str(error),
            )

        def load(start_date, end_date):
            return IncomeExpenseReportService.load_rows(
                db,
                user_id,
                start_date,
                end_date,
                account_id,
                include_in_reports,
            )

        rows = load(first, last)
        previous_rows = load(*compared) if compared else None

        top_expenses = IncomeExpenseReportService.order_transactions(
            IncomeExpenseReportService.transactions_query(
                db,
                user_id,
                first,
                last,
                CashFlowType.EXPENSE,
                account_id=account_id,
                include_in_reports=include_in_reports,
            ),
            TransactionSort.AMOUNT,
            SortOrder.DESC,
        ).limit(TOP_TRANSACTIONS_LIMIT).all()

        return {
            "period": period,
            "start_date": first,
            "end_date": last,
            "label": describe_range(first, last),
            "compare": compare,
            "compare_start_date": compared[0] if compared else None,
            "compare_end_date": compared[1] if compared else None,
            "compare_label": describe_range(*compared) if compared else None,
            "granularity": resolved,
            "matrix_granularity": matrix_granularity,
            "financial_year_start_month": start_month,
            "account_id": account_id,
            "include_in_reports": include_in_reports,
            "summary": IncomeExpenseReportService.summarize_range(rows, first, last, today),
            "comparison": (
                IncomeExpenseReportService.summarize_range(previous_rows, *compared, today)
                if compared
                else None
            ),
            "trend": build_trend(rows, buckets),
            "expense_categories": build_breakdown(rows, CashFlowType.EXPENSE, previous_rows),
            "income_categories": build_breakdown(rows, CashFlowType.INCOME, previous_rows),
            "expense_matrix": build_matrix(rows, matrix_buckets, CashFlowType.EXPENSE),
            "income_matrix": build_matrix(rows, matrix_buckets, CashFlowType.INCOME),
            "accounts": build_account_breakdown(rows),
            "top_expenses": [
                IncomeExpenseReportService.map_transaction(txn)
                for txn in top_expenses
            ],
        }

    # -----------------------------
    # Drill-down (transactions behind a total)
    # -----------------------------
    @staticmethod
    def get_transactions(
        db: Session,
        user_id,
        from_date: date,
        to_date: date,
        flow: str,
        category_id=None,
        subcategory_id=None,
        without_subcategory: bool = False,
        account_id=None,
        include_in_reports: bool = False,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
        sort_by: str = TransactionSort.DATE,
        sort_order: str = SortOrder.DESC,
    ):
        if from_date > to_date:
            raise HTTPException(
                status_code=400,
                detail="from_date must be before or equal to to_date",
            )
        if flow not in CashFlowType.ALL:
            raise HTTPException(
                status_code=400,
                detail=f"flow must be one of {CashFlowType.ALL}",
            )
        if sort_by not in TransactionSort.ALL:
            raise HTTPException(
                status_code=400,
                detail=f"sort_by must be one of {TransactionSort.ALL}",
            )
        if sort_order not in SortOrder.ALL:
            raise HTTPException(
                status_code=400,
                detail=f"sort_order must be one of {SortOrder.ALL}",
            )
        if without_subcategory and subcategory_id:
            raise HTTPException(
                status_code=400,
                detail="Use subcategory_id or without_subcategory, not both",
            )

        query = IncomeExpenseReportService.transactions_query(
            db,
            user_id,
            from_date,
            to_date,
            flow,
            category_id,
            subcategory_id,
            without_subcategory,
            account_id,
            include_in_reports,
        )

        total = query.count()
        total_amount = query.with_entities(
            func.coalesce(func.sum(func.abs(Transaction.amount)), 0)
        ).order_by(None).scalar()

        items = IncomeExpenseReportService.order_transactions(
            query,
            sort_by,
            sort_order,
        ).offset((page - 1) * page_size).limit(page_size).all()

        return {
            "items": [
                IncomeExpenseReportService.map_transaction(txn)
                for txn in items
            ],
            "total": total,
            "total_amount": money(total_amount or 0),
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size),
        }
