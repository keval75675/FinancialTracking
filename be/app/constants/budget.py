class BudgetStatus:

    # Budget is tracked against transactions
    ACTIVE = "ACTIVE"

    # Kept for history only - hidden from the default list
    ARCHIVED = "ARCHIVED"

    ALL = [ACTIVE, ARCHIVED]


class BudgetPeriodType:

    MONTHLY = "MONTHLY"

    QUARTERLY = "QUARTERLY"

    HALF_YEARLY = "HALF_YEARLY"

    YEARLY = "YEARLY"

    ALL = [MONTHLY, QUARTERLY, HALF_YEARLY, YEARLY]

    # Length of one budget period in months
    MONTHS_PER_PERIOD = {
        MONTHLY: 1,
        QUARTERLY: 3,
        HALF_YEARLY: 6,
        YEARLY: 12,
    }


class BudgetItemStatus:

    # Spent less than alert_percentage of the planned amount
    ON_TRACK = "ON_TRACK"

    # Spent alert_percentage or more, but not above the planned amount
    WARNING = "WARNING"

    # Spent more than the planned amount
    EXCEEDED = "EXCEEDED"

    ALL = [ON_TRACK, WARNING, EXCEEDED]


# Items are flagged WARNING once this % of the planned amount is spent
DEFAULT_ALERT_PERCENTAGE = 80

# Number of periods returned by the history endpoint
DEFAULT_HISTORY_COUNT = 6
MAX_HISTORY_COUNT = 24

# Number of past months averaged by the suggestions endpoint
DEFAULT_SUGGESTION_MONTHS = 3
MAX_SUGGESTION_MONTHS = 24
