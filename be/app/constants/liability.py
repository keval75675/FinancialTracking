class LiabilityStatus:

    # Being repaid
    ACTIVE = "ACTIVE"

    # Fully repaid / foreclosed / settled - kept for history
    CLOSED = "CLOSED"

    ALL = [ACTIVE, CLOSED]


class LiabilityType:

    HOME_LOAN = "HOME_LOAN"

    VEHICLE_LOAN = "VEHICLE_LOAN"

    PERSONAL_LOAN = "PERSONAL_LOAN"

    EDUCATION_LOAN = "EDUCATION_LOAN"

    GOLD_LOAN = "GOLD_LOAN"

    LOAN_AGAINST_PROPERTY = "LOAN_AGAINST_PROPERTY"

    CREDIT_CARD = "CREDIT_CARD"

    # Money borrowed from friends / family
    BORROWED = "BORROWED"

    OTHER = "OTHER"

    ALL = [
        HOME_LOAN,
        VEHICLE_LOAN,
        PERSONAL_LOAN,
        EDUCATION_LOAN,
        GOLD_LOAN,
        LOAN_AGAINST_PROPERTY,
        CREDIT_CARD,
        BORROWED,
        OTHER,
    ]


class InterestType:

    # Interest on the outstanding principal (most bank loans)
    REDUCING = "REDUCING"

    # Interest on the original principal for the whole tenure
    FLAT = "FLAT"

    ALL = [REDUCING, FLAT]


class LiabilityPaymentType:

    # Regular instalment - split into interest and principal
    EMI = "EMI"

    # Part payment / foreclosure - reduces the principal only
    PREPAYMENT = "PREPAYMENT"

    # Processing fee, penalty, late fee ... - does not reduce the principal
    CHARGES = "CHARGES"

    ALL = [EMI, PREPAYMENT, CHARGES]

    # Payments made on the same date are applied in this order
    # (the EMI is charged before a prepayment of the same day)
    LEDGER_ORDER = {
        EMI: 0,
        PREPAYMENT: 1,
        CHARGES: 2,
    }


class RateAdjustment:

    # The lender keeps the EMI - the loan ends sooner / later
    # (what most banks do by default on a floating rate change)
    TENURE = "TENURE"

    # The lender revises the EMI so the loan still ends on time
    EMI = "EMI"

    ALL = [TENURE, EMI]


# Longest repayment schedule (50 years) - tenure upper bound and the
# safety cap of every projected schedule
MAX_TENURE_MONTHS = 600

# Active liabilities with an EMI due within this many days are flagged
# as "due soon"
DUE_SOON_DAYS = 7

# EMI auto-pay: name of the recurring transaction posting the EMIs
AUTO_PAY_NAME_PREFIX = "EMI - "

# Bank statement import: a debit is the same EMI as one already recorded
# (auto-posted / linked to a loan payment) when the account and amount are
# the same and the dates are at most this many days apart (banks may debit
# a few days after the due date - weekends, holidays)
EMI_IMPORT_MATCH_DAYS = 5
