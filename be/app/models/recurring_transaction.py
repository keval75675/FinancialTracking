import uuid

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class RecurringTransaction(Base):
    """
    Template (master) of a transaction that repeats on a schedule,
    e.g. salary, rent, SIP, subscriptions, EMI.

    Due occurrences are posted into the `transactions` table
    automatically, so no manual entry is needed.

    With liability_id set it is the EMI auto-pay of a loan: the amount of
    every occurrence is the EMI in force on its date (rate changes, the
    smaller last EMI) and a liability payment is recorded with it - see
    LiabilityAutoPayService. Database script: database/liability_auto_pay.sql
    """

    __tablename__ = "recurring_transactions"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Friendly label, e.g. "House Rent", "Netflix"
    name = Column(
        String(150),
        nullable=False,
    )

    # Description of the posted transaction (defaults to name when empty)
    description = Column(
        Text,
    )

    # Same sign convention as transactions:
    # negative = expense / money out, positive = income / money in
    amount = Column(
        Numeric(18, 2),
        nullable=False,
    )

    type_id = Column(
        Integer,
        ForeignKey("types.id"),
        nullable=False,
    )

    category_id = Column(
        Integer,
        ForeignKey("categories.id"),
        nullable=False,
    )

    subcategory_id = Column(
        Integer,
        ForeignKey("subcategories.id"),
    )

    account_id = Column(
        Integer,
        ForeignKey("accounts.id"),
        nullable=False,
    )

    # --------------------------------------------
    # Schedule
    # --------------------------------------------

    # DAILY / WEEKLY / MONTHLY / QUARTERLY / HALF_YEARLY / YEARLY
    frequency = Column(
        String(20),
        nullable=False,
        default="MONTHLY",
    )

    # Repeat every N periods (every 2 weeks, every 3 months, ...)
    interval_count = Column(
        Integer,
        nullable=False,
        default=1,
    )

    # MONTHLY / QUARTERLY / HALF_YEARLY / YEARLY only: 1 - 31.
    # Clamped to the last day of shorter months (31 = month end).
    # Empty = day of start_date.
    day_of_month = Column(
        Integer,
    )

    # WEEKLY only: 0 = Monday ... 6 = Sunday. Empty = weekday of start_date.
    day_of_week = Column(
        Integer,
    )

    start_date = Column(
        Date,
        nullable=False,
    )

    # Optional end: stops after this date ...
    end_date = Column(
        Date,
    )

    # ... and / or after this many transactions were posted
    max_occurrences = Column(
        Integer,
    )

    # ACTIVE / PAUSED / COMPLETED
    status = Column(
        String(20),
        nullable=False,
        default="ACTIVE",
    )

    # --------------------------------------------
    # Run tracking (maintained by the system)
    # --------------------------------------------

    # Next date a transaction is due. Empty when the schedule has ended.
    next_run_date = Column(
        Date,
        index=True,
    )

    # Date of the last posted occurrence
    last_run_date = Column(
        Date,
    )

    # Number of transactions posted so far
    occurrences_count = Column(
        Integer,
        nullable=False,
        default=0,
    )

    remarks = Column(
        Text,
    )

    # EMI auto-pay of this loan (one per loan). Deleting the loan deletes
    # the auto-pay; transactions already posted are kept.
    liability_id = Column(
        UUID(as_uuid=True),
        ForeignKey("liabilities.id", ondelete="CASCADE"),
        nullable=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    type = relationship("Type")
    category = relationship("Category")
    subcategory = relationship("SubCategory")
    account = relationship("Account")
    liability = relationship("Liability", viewonly=True)

    __table_args__ = (
        # A loan has at most one EMI auto-pay
        Index(
            "ux_recurring_transactions_liability",
            "liability_id",
            unique=True,
        ),
    )


# Registers Liability so RecurringTransaction.liability resolves even when
# only this module is imported (e.g. the scheduler run from cron).
from app.models.liability import Liability  # noqa: E402,F401
