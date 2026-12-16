class FixedDepositStatus:

    ACTIVE = "ACTIVE"

    MATURED = "MATURED"

    CLOSED = "CLOSED"

    RENEWED = "RENEWED"

    ALL = [ACTIVE, MATURED, CLOSED, RENEWED]


class CompoundingFrequency:

    MONTHLY = "MONTHLY"

    QUARTERLY = "QUARTERLY"

    HALF_YEARLY = "HALF_YEARLY"

    YEARLY = "YEARLY"

    SIMPLE = "SIMPLE"

    ALL = [MONTHLY, QUARTERLY, HALF_YEARLY, YEARLY, SIMPLE]

    PERIODS_PER_YEAR = {
        MONTHLY: 12,
        QUARTERLY: 4,
        HALF_YEARLY: 2,
        YEARLY: 1,
    }


class InterestPayout:

    # Interest is re-invested and paid along with principal on maturity
    CUMULATIVE = "CUMULATIVE"

    MONTHLY = "MONTHLY"

    QUARTERLY = "QUARTERLY"

    HALF_YEARLY = "HALF_YEARLY"

    YEARLY = "YEARLY"

    ALL = [CUMULATIVE, MONTHLY, QUARTERLY, HALF_YEARLY, YEARLY]

    PAYOUTS_PER_YEAR = {
        MONTHLY: 12,
        QUARTERLY: 4,
        HALF_YEARLY: 2,
        YEARLY: 1,
    }


# Number of days used to convert tenure days into years
DAYS_IN_YEAR = 365

# FDs maturing within this many days are flagged as "maturing soon"
MATURING_SOON_DAYS = 30
