class ReportPeriod:

    # 1st of this month -> today
    THIS_MONTH = "THIS_MONTH"

    LAST_MONTH = "LAST_MONTH"

    # Quarters follow the financial year (Apr-Jun, Jul-Sep, ... for April)
    THIS_QUARTER = "THIS_QUARTER"

    LAST_QUARTER = "LAST_QUARTER"

    # This month and the months before it, up to today
    LAST_3_MONTHS = "LAST_3_MONTHS"

    LAST_6_MONTHS = "LAST_6_MONTHS"

    LAST_12_MONTHS = "LAST_12_MONTHS"

    # Start of the financial year -> today
    FY_TO_DATE = "FY_TO_DATE"

    PREVIOUS_FY = "PREVIOUS_FY"

    # 1 January -> today
    YEAR_TO_DATE = "YEAR_TO_DATE"

    PREVIOUS_YEAR = "PREVIOUS_YEAR"

    # from_date / to_date as entered
    CUSTOM = "CUSTOM"

    ALL = [
        THIS_MONTH,
        LAST_MONTH,
        THIS_QUARTER,
        LAST_QUARTER,
        LAST_3_MONTHS,
        LAST_6_MONTHS,
        LAST_12_MONTHS,
        FY_TO_DATE,
        PREVIOUS_FY,
        YEAR_TO_DATE,
        PREVIOUS_YEAR,
        CUSTOM,
    ]

    # "Previous period" of a preset = the range moved back this many months
    # (THIS_MONTH 1 - 15 Nov -> 1 - 15 Oct, FY_TO_DATE -> same dates last FY)
    PREVIOUS_PERIOD_MONTHS = {
        THIS_MONTH: 1,
        LAST_MONTH: 1,
        THIS_QUARTER: 3,
        LAST_QUARTER: 3,
        LAST_3_MONTHS: 3,
        LAST_6_MONTHS: 6,
        LAST_12_MONTHS: 12,
        FY_TO_DATE: 12,
        PREVIOUS_FY: 12,
        YEAR_TO_DATE: 12,
        PREVIOUS_YEAR: 12,
    }


class CompareMode:

    # The period just before (see ReportPeriod.PREVIOUS_PERIOD_MONTHS)
    PREVIOUS_PERIOD = "PREVIOUS_PERIOD"

    # Same dates one year earlier
    SAME_PERIOD_LAST_YEAR = "SAME_PERIOD_LAST_YEAR"

    NONE = "NONE"

    ALL = [PREVIOUS_PERIOD, SAME_PERIOD_LAST_YEAR, NONE]


class Granularity:

    # Picked from the length of the range (see AUTO_* below)
    AUTO = "AUTO"

    DAY = "DAY"

    # Monday - Sunday
    WEEK = "WEEK"

    MONTH = "MONTH"

    # Follows the financial year, like ReportPeriod.THIS_QUARTER
    QUARTER = "QUARTER"

    ALL = [AUTO, DAY, WEEK, MONTH, QUARTER]


class CashFlowType:

    # Money in - positive transaction amounts
    INCOME = "INCOME"

    # Money out - negative transaction amounts
    EXPENSE = "EXPENSE"

    ALL = [INCOME, EXPENSE]


class NetWorthComponent:

    BANK_ACCOUNTS = "BANK_ACCOUNTS"

    MUTUAL_FUNDS = "MUTUAL_FUNDS"

    STOCKS = "STOCKS"

    FIXED_DEPOSITS = "FIXED_DEPOSITS"

    # Open EPF / PPF accounts (balance + accrued interest, never the EPS
    # pension share) - only listed when the user has one
    PROVIDENT_FUNDS = "PROVIDENT_FUNDS"

    # Gold holdings (physical / digital / SGB - grams x rate)
    GOLD = "GOLD"

    # Small saving schemes: SSY, NSC, KVP, SCSS, Post Office RD
    SAVING_SCHEMES = "SAVING_SCHEMES"

    # Holdings of any other investment type (NPS, LIC, unknown types)
    OTHER_INVESTMENTS = "OTHER_INVESTMENTS"

    # Order of the net worth components. The component of an investment
    # type: app/constants/investment_type.py (INVESTMENT_TYPES)
    ORDER = [
        BANK_ACCOUNTS,
        MUTUAL_FUNDS,
        STOCKS,
        FIXED_DEPOSITS,
        PROVIDENT_FUNDS,
        GOLD,
        SAVING_SCHEMES,
        OTHER_INVESTMENTS,
    ]


class AttentionType:

    # EMIs due before today that are not paid
    OVERDUE_EMI = "OVERDUE_EMI"

    # Next EMI due within DUE_SOON_DAYS (app/constants/liability.py)
    EMI_DUE_SOON = "EMI_DUE_SOON"

    # Active FD past its maturity date - mark it matured / renewed
    FD_OVERDUE = "FD_OVERDUE"

    # Active FD maturing within MATURING_SOON_DAYS (app/constants/fixed_deposit.py)
    FD_MATURING_SOON = "FD_MATURING_SOON"

    # Holding prices not updated for STALE_PRICE_DAYS
    STALE_PRICES = "STALE_PRICES"

    # Open PPF past its maturity - extend it or close it
    PPF_MATURED = "PPF_MATURED"

    # PPF maturing within PPF_MATURING_SOON_DAYS (app/constants/provident_fund.py)
    PPF_MATURING_SOON = "PPF_MATURING_SOON"

    # Last quarter of the financial year and the PPF minimum deposit of the
    # year is not made yet (the account would be discontinued)
    PPF_MINIMUM_DUE = "PPF_MINIMUM_DUE"

    # PPF deposits of the year (all PPF accounts together) above the yearly limit
    PPF_LIMIT_EXCEEDED = "PPF_LIMIT_EXCEEDED"

    ALL = [
        OVERDUE_EMI,
        EMI_DUE_SOON,
        FD_OVERDUE,
        FD_MATURING_SOON,
        STALE_PRICES,
        PPF_MATURED,
        PPF_MATURING_SOON,
        PPF_MINIMUM_DUE,
        PPF_LIMIT_EXCEEDED,
    ]


class AttentionSeverity:

    DANGER = "DANGER"

    WARNING = "WARNING"

    INFO = "INFO"

    # Most important first
    ORDER = {
        DANGER: 0,
        WARNING: 1,
        INFO: 2,
    }


class UpcomingType:

    EMI = "EMI"

    FD_MATURITY = "FD_MATURITY"

    PPF_MATURITY = "PPF_MATURITY"

    ALL = [EMI, FD_MATURITY, PPF_MATURITY]


class TransactionSort:

    DATE = "date"

    # By size - biggest income / expense first when descending
    AMOUNT = "amount"

    ALL = [DATE, AMOUNT]


class SortOrder:

    ASC = "asc"

    DESC = "desc"

    ALL = [ASC, DESC]


class TimelineStep:

    # Points of the liability balance timeline - picked from its length
    # (see TIMELINE_*_MAX_MONTHS)
    MONTH = "MONTH"

    # Calendar quarters (Mar, Jun, Sep, Dec)
    QUARTER = "QUARTER"

    YEAR = "YEAR"

    ALL = [MONTH, QUARTER, YEAR]

    MONTHS = {
        MONTH: 1,
        QUARTER: 3,
        YEAR: 12,
    }


# Default when the user has no financial year start month (April)
DEFAULT_FINANCIAL_YEAR_START_MONTH = 4

# Granularity.AUTO: DAY up to this many days, WEEK up to AUTO_WEEK_MAX_DAYS,
# MONTH up to AUTO_MONTH_MAX_MONTHS months, QUARTER beyond
AUTO_DAY_MAX_DAYS = 31
AUTO_WEEK_MAX_DAYS = 92
AUTO_MONTH_MAX_MONTHS = 36

# Longest trend - a day by day trend of several years is refused
MAX_TREND_BUCKETS = 400

# Biggest expenses listed in the income / expense report
TOP_TRANSACTIONS_LIMIT = 10

# Drill-down transaction list
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

# Holdings whose price was updated longer ago are flagged
STALE_PRICE_DAYS = 30

# EMIs / FD maturities listed as upcoming on the overview
UPCOMING_DAYS = 30

# Investments tab: gainers / losers listed
TOP_MOVERS_LIMIT = 5

# Investments tab: share of the portfolio held by the biggest positions
CONCENTRATION_TOP_COUNT = 5

# Investments tab: FD maturities per month from this month on
MATURITY_LADDER_MONTHS = 12

# Liabilities tab: balance timeline by month up to this many months,
# by quarter up to TIMELINE_QUARTER_MAX_MONTHS, by year beyond
TIMELINE_MONTH_MAX_MONTHS = 60
TIMELINE_QUARTER_MAX_MONTHS = 180

# Liabilities tab: how far the timeline goes when no loan has an EMI schedule
TIMELINE_DEFAULT_MONTHS_AHEAD = 12
