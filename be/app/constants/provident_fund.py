class SchemeType:

    # Employees' Provident Fund - salary deductions, EPFO passbook
    EPF = "EPF"

    # Public Provident Fund - deposits from the bank, 15 year scheme
    PPF = "PPF"

    ALL = [EPF, PPF]


class ProvidentFundStatus:

    # Contributions expected
    ACTIVE = "ACTIVE"

    # No new contributions (EPF: left the employer, not yet transferred /
    # settled; PPF: extended without deposits). Still earns interest and
    # is still part of the net worth.
    INACTIVE = "INACTIVE"

    # Settled / transferred / matured and paid out - kept for history
    CLOSED = "CLOSED"

    ALL = [ACTIVE, INACTIVE, CLOSED]

    # Part of the net worth / investments
    OPEN = [ACTIVE, INACTIVE]


class EntryType:

    # Balance when tracking starts (at most one, the first entry)
    OPENING_BALANCE = "OPENING_BALANCE"

    # EPF monthly contribution / PPF deposit
    CONTRIBUTION = "CONTRIBUTION"

    # Interest of a financial year (interest_fy) as credited / edited -
    # replaces the calculated interest of that year
    INTEREST = "INTEREST"

    # EPF advance / PPF partial withdrawal / final payout
    WITHDRAWAL = "WITHDRAWAL"

    # EPF balance moved in from / out to another member id
    TRANSFER_IN = "TRANSFER_IN"

    TRANSFER_OUT = "TRANSFER_OUT"

    ALL = [
        OPENING_BALANCE,
        CONTRIBUTION,
        INTEREST,
        WITHDRAWAL,
        TRANSFER_IN,
        TRANSFER_OUT,
    ]

    # Raise the balance
    CREDITS = [OPENING_BALANCE, CONTRIBUTION, INTEREST, TRANSFER_IN]

    # Lower the balance
    DEBITS = [WITHDRAWAL, TRANSFER_OUT]

    # Entries of the same date are applied in this order (money comes in
    # before it goes out)
    LEDGER_ORDER = {
        OPENING_BALANCE: 0,
        TRANSFER_IN: 1,
        CONTRIBUTION: 2,
        INTEREST: 3,
        WITHDRAWAL: 4,
        TRANSFER_OUT: 5,
    }

    # A bank transaction can be linked to these (PPF deposit = money out,
    # withdrawal / payout = money in)
    LINKABLE = {
        CONTRIBUTION: "OUT",
        WITHDRAWAL: "IN",
    }


class InterestSource:

    # INTEREST entry (credited / edited by the user)
    ACTUAL = "ACTUAL"

    # Completed financial year without an INTEREST entry - calculated
    # from the rates and credited on 31 March
    CALCULATED = "CALCULATED"

    # Current financial year - earned so far, not credited yet
    ACCRUED = "ACCRUED"


class RateSource:

    # Rate declared by EPFO / notified by the government (user_id empty)
    OFFICIAL = "OFFICIAL"

    # The user's own rate - replaces the official rate of the same date
    USER = "USER"


class ContributionFrequency:

    MONTHLY = "MONTHLY"

    YEARLY = "YEARLY"

    ALL = [MONTHLY, YEARLY]


class WarningCode:

    # PPF deposits of a financial year above PPF_MAX_YEARLY_DEPOSIT
    PPF_LIMIT_EXCEEDED = "PPF_LIMIT_EXCEEDED"

    # Completed financial year with PPF deposits below
    # PPF_MIN_YEARLY_DEPOSIT - the account becomes discontinued
    PPF_MINIMUM_NOT_MET = "PPF_MINIMUM_NOT_MET"

    # PPF deposit after maturity without an extension that allows deposits
    PPF_DEPOSIT_AFTER_MATURITY = "PPF_DEPOSIT_AFTER_MATURITY"

    # Withdrawals / transfers out above the balance (missing entries)
    NEGATIVE_BALANCE = "NEGATIVE_BALANCE"


# Provident funds always follow the Indian financial year (April - March),
# whatever the financial year start month of the user
FINANCIAL_YEAR_START_MONTH = 4

# PPF: interest of a month is paid on the lowest balance between the 5th
# and the end of the month - deposits up to the 5th count for the month.
PPF_DEPOSIT_CUTOFF_DAY = 5

# EPF: contributions earn interest from the month after they are credited
# (withdrawals stop earning from the month they are made)
EPF_DEPOSIT_CUTOFF_DAY = 0

# PPF deposit limits per financial year (the maximum is a warning only)
PPF_MIN_YEARLY_DEPOSIT = 500
PPF_MAX_YEARLY_DEPOSIT = 150000

# PPF matures 15 full financial years after the end of the year of opening,
# extendable in blocks of 5 years
PPF_TENURE_YEARS = 15
PPF_EXTENSION_YEARS = 5

# PPF maturing within this many days is flagged (an extension has to be
# asked for within a year of maturity)
PPF_MATURING_SOON_DAYS = 90

# Overview: PPF minimum deposit of the year not made yet - flagged from
# this month on (January = the last quarter of the financial year)
PPF_MINIMUM_DUE_FROM_MONTH = 1

# Calculator (projection) upper bound
MAX_PROJECTION_YEARS = 60

# First / last financial year accepted (starting year)
MIN_FINANCIAL_YEAR = 1950
MAX_FINANCIAL_YEAR = 2200
