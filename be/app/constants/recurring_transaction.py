class RecurringStatus:

    # Schedule is running - due occurrences are posted as transactions
    ACTIVE = "ACTIVE"

    # Temporarily stopped by the user - nothing is posted until resumed
    PAUSED = "PAUSED"

    # Schedule has ended (end date reached / all occurrences posted).
    # Set by the system, never chosen directly by the user.
    COMPLETED = "COMPLETED"

    ALL = [ACTIVE, PAUSED, COMPLETED]

    # Statuses the user can switch to via PUT /{id}/status
    USER_SETTABLE = [ACTIVE, PAUSED]


class RecurringFrequency:

    DAILY = "DAILY"

    WEEKLY = "WEEKLY"

    MONTHLY = "MONTHLY"

    QUARTERLY = "QUARTERLY"

    HALF_YEARLY = "HALF_YEARLY"

    YEARLY = "YEARLY"

    ALL = [DAILY, WEEKLY, MONTHLY, QUARTERLY, HALF_YEARLY, YEARLY]

    # Month based frequencies (use day_of_month) and their length in months
    MONTHS_PER_PERIOD = {
        MONTHLY: 1,
        QUARTERLY: 3,
        HALF_YEARLY: 6,
        YEARLY: 12,
    }


# "Every N periods" upper bound (e.g. every 365 days / every 52 weeks)
MAX_INTERVAL_COUNT = 365

# Number of dates returned by the schedule preview
DEFAULT_PREVIEW_COUNT = 5
MAX_PREVIEW_COUNT = 24

# Safety cap: max transactions posted for ONE recurring transaction in a
# single run (e.g. a DAILY schedule started years ago). Anything left is
# posted by the next run.
MAX_POSTINGS_PER_RUN = 500

# Background scheduler (see app/jobs/recurring_transaction_job.py)
SCHEDULER_ENABLED_ENV = "RECURRING_SCHEDULER_ENABLED"
SCHEDULER_INTERVAL_ENV = "RECURRING_SCHEDULER_INTERVAL_MINUTES"
DEFAULT_SCHEDULER_INTERVAL_MINUTES = 60


class CalendarOccurrenceStatus:

    # The transaction was already added to transactions
    POSTED = "POSTED"

    # Date passed but not posted yet - the next scheduler run posts it
    DUE = "DUE"

    # Upcoming date
    SCHEDULED = "SCHEDULED"

    # Would occur, but the recurring transaction is paused
    PAUSED = "PAUSED"

    ALL = [POSTED, DUE, SCHEDULED, PAUSED]


# Longest date range the calendar endpoint returns (a year view)
MAX_CALENDAR_RANGE_DAYS = 366
