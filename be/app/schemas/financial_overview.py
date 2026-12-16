from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel


# --------------------------------------------
# Income / expense totals (shared by the overview and the report)
# --------------------------------------------

class IncomeExpenseSummary(BaseModel):
    income: Decimal = Decimal("0")
    # money out, as a positive number
    expense: Decimal = Decimal("0")
    # income - expense (negative = spent more than earned)
    savings: Decimal = Decimal("0")
    # savings as % of income - empty without income
    savings_rate: Optional[Decimal] = None
    # per month of the range (up to today for "to date" periods)
    average_monthly_income: Decimal = Decimal("0")
    average_monthly_expense: Decimal = Decimal("0")
    income_count: int = 0
    expense_count: int = 0


# --------------------------------------------
# Overview tab (as of today - no date filter)
# --------------------------------------------

class NetWorthComponentResponse(BaseModel):
    # BANK_ACCOUNTS / MUTUAL_FUNDS / STOCKS / FIXED_DEPOSITS /
    # PROVIDENT_FUNDS (only with an open EPF / PPF) / GOLD /
    # SAVING_SCHEMES / OTHER_INVESTMENTS (these three only when held)
    component: str
    amount: Decimal
    # accounts / holdings / deposits
    count: int
    # % of the (positive) assets
    share_percentage: Decimal = Decimal("0")


class NetWorthLiabilityResponse(BaseModel):
    liability_type: str
    # outstanding principal
    amount: Decimal
    count: int


class NetWorthBankAccount(BaseModel):
    account_id: int
    account_name: Optional[str] = None
    balance: Decimal


class NetWorthResponse(BaseModel):
    # total_assets - total_liabilities
    net_worth: Decimal
    total_assets: Decimal
    # outstanding principal of the active liabilities
    total_liabilities: Decimal
    components: list[NetWorthComponentResponse] = []
    liabilities: list[NetWorthLiabilityResponse] = []
    bank_accounts: list[NetWorthBankAccount] = []
    # oldest price update of the market priced holdings (empty = none)
    prices_as_of: Optional[date] = None


class CashFlowSnapshot(BaseModel):
    # THIS_MONTH / FY_TO_DATE
    period: str
    start_date: date
    end_date: date
    label: str
    compare_start_date: Optional[date] = None
    compare_end_date: Optional[date] = None
    summary: IncomeExpenseSummary
    comparison: Optional[IncomeExpenseSummary] = None


class AttentionItem(BaseModel):
    # OVERDUE_EMI / EMI_DUE_SOON / FD_OVERDUE / FD_MATURING_SOON / STALE_PRICES /
    # PPF_MATURED / PPF_MATURING_SOON / PPF_MINIMUM_DUE / PPF_LIMIT_EXCEEDED
    type: str
    # DANGER / WARNING / INFO
    severity: str
    # liability / FD / provident fund id (empty for STALE_PRICES, PPF_LIMIT_EXCEEDED)
    reference_id: Optional[str] = None
    name: Optional[str] = None
    # due / maturity date; STALE_PRICES: oldest price update
    event_date: Optional[date] = None
    # EMI / maturity amount; STALE_PRICES: value of the holdings;
    # PPF_MATURED / PPF_MATURING_SOON: value of the PPF;
    # PPF_MINIMUM_DUE: still to deposit; PPF_LIMIT_EXCEEDED: above the limit
    amount: Optional[Decimal] = None
    # OVERDUE_EMI: EMIs overdue; STALE_PRICES: holdings;
    # PPF_LIMIT_EXCEEDED: PPF accounts with deposits this year
    count: Optional[int] = None


class UpcomingItem(BaseModel):
    # EMI / FD_MATURITY / PPF_MATURITY
    type: str
    reference_id: str
    name: str
    # due / maturity date
    event_date: date
    amount: Optional[Decimal] = None
    # EMI posted by auto-pay
    is_auto_pay: bool = False


class FinancialOverviewResponse(BaseModel):
    as_of: date
    financial_year_start_month: int
    net_worth: NetWorthResponse
    # this month and the financial year so far
    cash_flow: list[CashFlowSnapshot] = []
    # most important first
    attention: list[AttentionItem] = []
    # soonest first
    upcoming: list[UpcomingItem] = []


# --------------------------------------------
# Income & Expense tab
# --------------------------------------------

class TrendBucket(BaseModel):
    # "2025-04" (month / quarter), "2025-04-07" (day / week start)
    key: str
    label: str
    # cut off at the report range
    start_date: date
    end_date: date


class TrendPoint(TrendBucket):
    income: Decimal
    expense: Decimal
    savings: Decimal


class BreakdownLine(BaseModel):
    amount: Decimal
    # % of the flow total
    share_percentage: Decimal
    transactions_count: int
    # amount of the compared period (empty when not compared)
    previous_amount: Optional[Decimal] = None


class SubCategoryBreakdown(BreakdownLine):
    # empty = transactions without a sub category
    subcategory_id: Optional[int] = None
    subcategory_name: Optional[str] = None


class CategoryBreakdown(BreakdownLine):
    category_id: int
    category_name: Optional[str] = None
    subcategories: list[SubCategoryBreakdown] = []


class MatrixSubCategoryRow(BaseModel):
    subcategory_id: Optional[int] = None
    subcategory_name: Optional[str] = None
    # one amount per column
    amounts: list[Decimal] = []
    total: Decimal


class MatrixRow(BaseModel):
    category_id: int
    category_name: Optional[str] = None
    amounts: list[Decimal] = []
    total: Decimal
    subcategories: list[MatrixSubCategoryRow] = []


class CategoryMatrix(BaseModel):
    # INCOME / EXPENSE
    flow: str
    columns: list[TrendBucket] = []
    rows: list[MatrixRow] = []
    # column totals
    totals: list[Decimal] = []
    total: Decimal


class AccountBreakdown(BaseModel):
    account_id: Optional[int] = None
    account_name: Optional[str] = None
    income: Decimal
    expense: Decimal
    savings: Decimal
    income_count: int
    expense_count: int


class ReportTransaction(BaseModel):
    id: int
    txn_date: date
    description: Optional[str] = None
    # always positive - the flow tells income from expense
    amount: Decimal
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    subcategory_id: Optional[int] = None
    subcategory_name: Optional[str] = None
    account_id: Optional[int] = None
    account_name: Optional[str] = None
    # part of a split transaction
    split_group_id: Optional[str] = None


class IncomeExpenseReportResponse(BaseModel):
    period: str
    start_date: date
    end_date: date
    label: str
    compare: str
    compare_start_date: Optional[date] = None
    compare_end_date: Optional[date] = None
    compare_label: Optional[str] = None
    # resolved (never AUTO)
    granularity: str
    # columns of the category tables - days are shown as weeks
    matrix_granularity: str
    financial_year_start_month: int
    account_id: Optional[int] = None
    include_in_reports: bool = False
    summary: IncomeExpenseSummary
    comparison: Optional[IncomeExpenseSummary] = None
    trend: list[TrendPoint] = []
    # biggest first
    expense_categories: list[CategoryBreakdown] = []
    income_categories: list[CategoryBreakdown] = []
    expense_matrix: CategoryMatrix
    income_matrix: CategoryMatrix
    accounts: list[AccountBreakdown] = []
    # biggest expenses of the period
    top_expenses: list[ReportTransaction] = []


class ReportTransactionListResponse(BaseModel):
    items: list[ReportTransaction] = []
    total: int
    # sum of every matching transaction (all pages)
    total_amount: Decimal
    page: int
    page_size: int
    total_pages: int


# --------------------------------------------
# Investments tab (as of today - no date filter)
# --------------------------------------------

class InvestmentSummary(BaseModel):
    # open holdings + active FDs + open provident funds (same as the
    # investments of the net worth)
    total_value: Decimal
    # of the positions with a known cost (every FD and provident fund,
    # holdings with a purchase cost)
    total_invested: Decimal
    # value - invested of the positions with a known cost
    total_gain: Decimal
    gain_percentage: Optional[Decimal] = None
    holdings_count: int
    fixed_deposits_count: int
    provident_funds_count: int = 0
    # holdings without a purchase cost (e.g. stocks imported from a CAS statement)
    without_cost_count: int
    without_cost_value: Decimal


class AssetAllocation(BaseModel):
    # MUTUAL_FUNDS / STOCKS / FIXED_DEPOSITS / PROVIDENT_FUNDS / GOLD /
    # SAVING_SCHEMES / OTHER_INVESTMENTS
    asset: str
    amount: Decimal
    # empty when no position of the type has a known cost
    invested_amount: Optional[Decimal] = None
    gain: Optional[Decimal] = None
    gain_percentage: Optional[Decimal] = None
    count: int
    # % of the portfolio
    share_percentage: Decimal
    # value of the positions without a purchase cost
    without_cost_value: Decimal = Decimal("0")


class AccountAllocation(BaseModel):
    account_id: str
    account_name: Optional[str] = None
    # MF / STOCK / FD / ...
    account_type: Optional[str] = None
    amount: Decimal
    count: int
    share_percentage: Decimal


class GroupAllocation(BaseModel):
    # fund category / stock sector / investment type - empty = not specified
    name: Optional[str] = None
    amount: Decimal
    count: int
    # % of the funds / stocks
    share_percentage: Decimal


class HoldingLine(BaseModel):
    id: str
    name: str
    code: Optional[str] = None
    # MF / STOCK / GOLD / SSY / ...
    investment_type: str
    # Gold / Sukanya Samriddhi Yojana / ...
    type_label: Optional[str] = None
    # MARKET (units x price) / VALUE (amounts as entered)
    valuation_mode: Optional[str] = None
    # MUTUAL_FUNDS / STOCKS / GOLD / SAVING_SCHEMES / OTHER_INVESTMENTS
    asset: str
    account_id: str
    account_name: Optional[str] = None
    category: Optional[str] = None
    sector: Optional[str] = None
    units: Decimal
    # empty when no purchase cost is recorded
    average_price: Optional[Decimal] = None
    current_price: Decimal
    current_value: Decimal
    invested_amount: Optional[Decimal] = None
    gain: Optional[Decimal] = None
    gain_percentage: Optional[Decimal] = None
    has_cost: bool
    # % of the portfolio
    share_percentage: Decimal = Decimal("0")
    last_updated: Optional[datetime] = None
    # MF / STOCK: priced from the market data (no price yet: worth 0)
    has_price: bool = True
    price_source: Optional[str] = None
    day_change: Optional[Decimal] = None
    day_change_percentage: Optional[Decimal] = None
    # price not updated for STALE_PRICE_DAYS (VALUE types: a year)
    is_stale: bool = False


class TopMovers(BaseModel):
    # biggest gain % first
    gainers: list[HoldingLine] = []
    # biggest loss % first
    losers: list[HoldingLine] = []


class ConcentrationPosition(BaseModel):
    name: str
    asset: str
    amount: Decimal
    share_percentage: Decimal


class Concentration(BaseModel):
    positions_count: int
    top_count: int
    # share of the portfolio held by the top positions
    top_share_percentage: Decimal
    top_positions: list[ConcentrationPosition] = []


class FixedDepositLine(BaseModel):
    id: str
    name: str
    bank_name: Optional[str] = None
    account_id: str
    account_name: Optional[str] = None
    principal_amount: Decimal
    interest_rate: Decimal
    interest_payout: str
    start_date: date
    maturity_date: date
    maturity_amount: Decimal
    # as of today
    current_value: Decimal
    total_interest: Decimal
    # accrued (cumulative) / paid out pro rata (payout) so far
    interest_earned: Decimal
    interest_to_earn: Decimal
    # negative = past maturity
    days_remaining: int
    progress_percentage: Decimal
    is_overdue: bool
    is_maturing_soon: bool


class MaturityTotal(BaseModel):
    amount: Decimal
    principal_amount: Decimal
    count: int


class MaturityMonth(MaturityTotal):
    # "2025-11"
    key: str
    label: str
    start_date: date
    end_date: date


class MaturityLadder(BaseModel):
    # this month and the following ones
    months: list[MaturityMonth] = []
    # past maturity, still active
    overdue: MaturityTotal
    # after the last month
    later: MaturityTotal


class FixedDepositOverview(BaseModel):
    active_count: int
    total_principal: Decimal
    total_current_value: Decimal
    total_maturity_amount: Decimal
    interest_earned: Decimal
    interest_to_earn: Decimal
    # weighted by the principal
    average_interest_rate: Decimal
    maturing_soon_count: int
    overdue_count: int
    ladder: MaturityLadder
    # soonest maturity first
    deposits: list[FixedDepositLine] = []


class ProvidentFundLine(BaseModel):
    id: str
    name: str
    # EPF / PPF
    scheme_type: str
    # ACTIVE / INACTIVE
    status: str
    institution_name: Optional[str] = None
    account_id: str
    account_name: Optional[str] = None
    # interest credited so far included
    balance: Decimal
    # this financial year, not credited yet
    accrued_interest: Decimal
    current_value: Decimal
    # value - interest earned
    invested_amount: Decimal
    interest_earned: Decimal
    current_year_contributions: Decimal
    current_interest_rate: Decimal
    rate_is_provisional: bool = False
    # PPF only
    maturity_date: Optional[date] = None
    days_to_maturity: Optional[int] = None
    is_matured: bool = False
    is_maturing_soon: bool = False
    warnings_count: int = 0


class ProvidentFundOverview(BaseModel):
    count: int = 0
    epf_count: int = 0
    ppf_count: int = 0
    total_value: Decimal = Decimal("0")
    total_balance: Decimal = Decimal("0")
    accrued_interest: Decimal = Decimal("0")
    invested_amount: Decimal = Decimal("0")
    interest_earned: Decimal = Decimal("0")
    current_year_contributions: Decimal = Decimal("0")
    epf_value: Decimal = Decimal("0")
    ppf_value: Decimal = Decimal("0")
    # biggest first
    funds: list[ProvidentFundLine] = []


class InvestmentOverviewResponse(BaseModel):
    as_of: date
    # oldest price update of the holdings (empty = no holdings)
    prices_as_of: Optional[date] = None
    # holdings with a price older than STALE_PRICE_DAYS
    stale_count: int = 0
    summary: InvestmentSummary
    allocation: list[AssetAllocation] = []
    # biggest first
    accounts: list[AccountAllocation] = []
    fund_categories: list[GroupAllocation] = []
    stock_sectors: list[GroupAllocation] = []
    # every holding by its investment type (Gold, Sukanya Samriddhi Yojana ...)
    investment_types: list[GroupAllocation] = []
    # biggest first
    holdings: list[HoldingLine] = []
    top_movers: TopMovers
    concentration: Concentration
    fixed_deposits: FixedDepositOverview
    # open EPF / PPF accounts
    provident_funds: ProvidentFundOverview = ProvidentFundOverview()


# --------------------------------------------
# Liabilities tab (as of today - no date filter)
# --------------------------------------------

class LiabilityOverviewSummary(BaseModel):
    active_count: int
    closed_count: int
    # of the active liabilities
    total_borrowed: Decimal
    total_outstanding: Decimal
    principal_repaid: Decimal
    repaid_percentage: Decimal
    interest_paid: Decimal
    charges_paid: Decimal
    total_paid: Decimal
    # EMIs of the active loans with something left to repay
    total_monthly_emi: Decimal
    # still to pay as per the schedules
    remaining_interest: Decimal
    # interest paid + remaining interest
    lifetime_interest: Decimal
    # weighted by the outstanding principal, rate in force today
    average_interest_rate: Decimal
    # last EMI of the loans with an EMI schedule
    last_emi_date: Optional[date] = None
    # end of the last loan - empty while a loan without a schedule is open
    debt_free_date: Optional[date] = None
    # active loans without an EMI schedule (repay at your own pace)
    open_ended_count: int = 0
    overdue_count: int = 0
    overdue_emis: int = 0
    due_soon_count: int = 0


class LiabilityTypeLine(BaseModel):
    liability_type: str
    # outstanding principal
    amount: Decimal
    count: int
    monthly_emi: Decimal
    # % of the outstanding
    share_percentage: Decimal


class LiabilityLoanLine(BaseModel):
    id: str
    name: str
    liability_type: str
    lender_name: Optional[str] = None
    # ACTIVE / CLOSED
    status: str
    closed_date: Optional[date] = None
    start_date: date
    principal_amount: Decimal
    outstanding_principal: Decimal
    principal_paid: Decimal
    interest_paid: Decimal
    charges_paid: Decimal
    total_paid: Decimal
    # principal repaid %
    progress_percentage: Decimal
    current_interest_rate: Decimal
    # empty without an EMI schedule
    monthly_emi: Optional[Decimal] = None
    has_schedule: bool
    is_fully_paid: bool
    next_due_date: Optional[date] = None
    days_to_next_due: Optional[int] = None
    overdue_emis: int = 0
    is_overdue: bool = False
    is_due_soon: bool = False
    remaining_emis: Optional[int] = None
    remaining_interest: Optional[Decimal] = None
    projected_end_date: Optional[date] = None
    # EMIs posted by auto-pay
    is_auto_pay: bool = False
    # % of the outstanding of the active liabilities (0 when closed)
    share_percentage: Decimal


class TimelineSeries(BaseModel):
    id: str
    name: str
    liability_type: str


class TimelinePoint(BaseModel):
    # iso date of the point
    key: str
    # "Mar 2026", "2030", "Today"
    label: str
    point_date: date
    # after today - as per the repayment schedule
    is_projected: bool
    # outstanding principal of every series (same order)
    balances: list[Decimal] = []
    total: Decimal


class LiabilityTimeline(BaseModel):
    # MONTH / QUARTER / YEAR
    step: str
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    # index of the "Today" point (empty without active loans)
    today_index: Optional[int] = None
    # biggest outstanding first
    series: list[TimelineSeries] = []
    points: list[TimelinePoint] = []


class LiabilityOverviewResponse(BaseModel):
    as_of: date
    summary: LiabilityOverviewSummary
    # biggest first
    by_type: list[LiabilityTypeLine] = []
    # active first, soonest due first
    loans: list[LiabilityLoanLine] = []
    timeline: LiabilityTimeline
