from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.constants.financial_overview import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    CompareMode,
    Granularity,
    ReportPeriod,
    SortOrder,
    TransactionSort,
)
from app.database import SessionLocal
from app.dependencies import get_current_user
from app.schemas.financial_overview import (
    FinancialOverviewResponse,
    IncomeExpenseReportResponse,
    InvestmentOverviewResponse,
    LiabilityOverviewResponse,
    ReportTransactionListResponse,
)
from app.services.financial_overview_service import FinancialOverviewService
from app.services.income_expense_report_service import IncomeExpenseReportService
from app.services.investment_overview_service import InvestmentOverviewService
from app.services.liability_overview_service import LiabilityOverviewService

router = APIRouter()


# -----------------------------
# Database Session
# -----------------------------
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# -----------------------------
# Overview (as of today)
# -----------------------------
@router.get(
    "",
    response_model=FinancialOverviewResponse,
)
def get_overview(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Net worth, income / expense of this month and of the financial year
    so far, what needs attention and the EMIs / FD maturities coming up.
    """
    return FinancialOverviewService.get_overview(
        db,
        user_id,
    )


# -----------------------------
# Income & Expense report
# -----------------------------
@router.get(
    "/income-expense",
    response_model=IncomeExpenseReportResponse,
)
def get_income_expense_report(
    period: str = ReportPeriod.FY_TO_DATE,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    compare: str = CompareMode.PREVIOUS_PERIOD,
    granularity: str = Granularity.AUTO,
    account_id: Optional[int] = None,
    include_in_reports: bool = False,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Income / expense of a period (from_date / to_date for CUSTOM only),
    compared with the previous period or the same period last year.
    include_in_reports = also count the categories excluded from reports.
    """
    return IncomeExpenseReportService.get_report(
        db,
        user_id,
        period=period,
        from_date=from_date,
        to_date=to_date,
        compare=compare,
        granularity=granularity,
        account_id=account_id,
        include_in_reports=include_in_reports,
    )


# -----------------------------
# Drill-down (transactions behind a total)
# -----------------------------
@router.get(
    "/income-expense/transactions",
    response_model=ReportTransactionListResponse,
)
def get_income_expense_transactions(
    from_date: date,
    to_date: date,
    flow: str,
    category_id: Optional[int] = None,
    subcategory_id: Optional[int] = None,
    without_subcategory: bool = False,
    account_id: Optional[int] = None,
    include_in_reports: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    sort_by: str = TransactionSort.DATE,
    sort_order: str = SortOrder.DESC,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Transactions of one flow (INCOME / EXPENSE) with the same filters as
    the report - optionally of one category / sub category
    (without_subcategory = the ones without a sub category).
    """
    return IncomeExpenseReportService.get_transactions(
        db,
        user_id,
        from_date=from_date,
        to_date=to_date,
        flow=flow,
        category_id=category_id,
        subcategory_id=subcategory_id,
        without_subcategory=without_subcategory,
        account_id=account_id,
        include_in_reports=include_in_reports,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


# -----------------------------
# Investments (as of today)
# -----------------------------
@router.get(
    "/investments",
    response_model=InvestmentOverviewResponse,
)
def get_investments(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Portfolio as of today from the stored holdings and active FDs:
    value, invested, gain, allocation, holdings, FD maturities.
    """
    return InvestmentOverviewService.get_investments(
        db,
        user_id,
    )


# -----------------------------
# Liabilities (as of today)
# -----------------------------
@router.get(
    "/liabilities",
    response_model=LiabilityOverviewResponse,
)
def get_liabilities(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user),
):
    """
    Loans as of today: outstanding, repaid, EMIs, interest, debt free
    date, outstanding by type and the balance of every loan over its life
    (actual up to today, projected after).
    """
    return LiabilityOverviewService.get_liabilities(
        db,
        user_id,
    )
