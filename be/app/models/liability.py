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


class Liability(Base):
    """
    Money the user owes - home / vehicle / personal loan, credit card
    dues, money borrowed from family, ...

    Only the loan terms are stored. The outstanding principal, EMI split,
    next due date and repayment schedule are always derived from the terms,
    the rate changes and the recorded payments (see
    app/utils/liability_calculator.py and LiabilityService.map_liability),
    so editing / deleting a payment is reflected immediately.

    interest_rate / emi_amount / tenure are the terms the loan was taken
    with. Floating rate changes are recorded as LiabilityRateChange rows
    from their effective date on - they never rewrite the past.

    Database scripts: database/liability_tracking.sql,
    database/liability_rate_changes.sql
    """

    __tablename__ = "liabilities"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Friendly label, e.g. "SBI Home Loan"
    name = Column(
        String(150),
        nullable=False,
    )

    # HOME_LOAN / VEHICLE_LOAN / PERSONAL_LOAN / EDUCATION_LOAN / GOLD_LOAN /
    # LOAN_AGAINST_PROPERTY / CREDIT_CARD / BORROWED / OTHER
    liability_type = Column(
        String(30),
        nullable=False,
    )

    # Bank / NBFC / person the money is owed to
    lender_name = Column(
        String(150),
    )

    # Loan account / card number
    account_number = Column(
        String(100),
    )

    # Amount borrowed
    principal_amount = Column(
        Numeric(18, 2),
        nullable=False,
    )

    # % per annum. 0 = interest free
    interest_rate = Column(
        Numeric(6, 3),
        nullable=False,
        default=0,
    )

    # REDUCING / FLAT
    interest_type = Column(
        String(20),
        nullable=False,
        default="REDUCING",
    )

    # Disbursement date - interest is charged from here
    start_date = Column(
        Date,
        nullable=False,
    )

    # --------------------------------------------
    # EMI schedule (optional - empty tenure and EMI = no fixed schedule,
    # e.g. money borrowed from a friend)
    # --------------------------------------------

    tenure_months = Column(
        Integer,
    )

    # Instalment N is due N - 1 months after this date.
    # Defaults to one month after start_date.
    first_emi_date = Column(
        Date,
    )

    # EMI as per the lender. Empty = calculated from principal, rate and
    # tenure.
    emi_amount = Column(
        Numeric(18, 2),
    )

    # ACTIVE / CLOSED
    status = Column(
        String(20),
        nullable=False,
        default="ACTIVE",
    )

    # Filled when the liability is closed
    closed_date = Column(
        Date,
    )

    remarks = Column(
        Text,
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

    payments = relationship(
        "LiabilityPayment",
        back_populates="liability",
        cascade="all, delete-orphan",
    )

    rate_changes = relationship(
        "LiabilityRateChange",
        back_populates="liability",
        cascade="all, delete-orphan",
        order_by="LiabilityRateChange.effective_date",
    )

    # EMI auto-pay: the recurring transaction posting the EMIs
    # (RecurringTransaction.liability_id) - managed by LiabilityAutoPayService
    auto_pay = relationship(
        "RecurringTransaction",
        uselist=False,
        viewonly=True,
    )

    __table_args__ = (
        # Liability names are unique per user (case-insensitive)
        Index(
            "ux_liabilities_user_name",
            "user_id",
            func.lower(name),
            unique=True,
        ),
    )


class LiabilityPayment(Base):
    """
    One repayment made against a liability (EMI / prepayment / charges).

    principal_component / interest_component empty = the split is derived
    on read (EMI: interest for the month on the outstanding principal, the
    rest is principal; PREPAYMENT: all principal). Filled = the split as
    per the lender statement.
    """

    __tablename__ = "liability_payments"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Deleting a liability removes its payments
    liability_id = Column(
        UUID(as_uuid=True),
        ForeignKey("liabilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    payment_date = Column(
        Date,
        nullable=False,
    )

    # EMI / PREPAYMENT / CHARGES
    payment_type = Column(
        String(20),
        nullable=False,
        default="EMI",
    )

    # Total paid - always positive
    amount = Column(
        Numeric(18, 2),
        nullable=False,
    )

    # Optional manual split - both empty or both filled (add up to amount)
    principal_component = Column(
        Numeric(18, 2),
    )

    interest_component = Column(
        Numeric(18, 2),
    )

    # Optional link to the transaction the payment was made with (e.g. the
    # EMI debit of an imported bank statement). Deleting the transaction
    # keeps the payment and clears the link.
    transaction_id = Column(
        Integer,
        ForeignKey("transactions.id", ondelete="SET NULL"),
    )

    remarks = Column(
        Text,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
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

    liability = relationship("Liability", back_populates="payments")
    transaction = relationship("Transaction")

    __table_args__ = (
        # A transaction pays at most one liability payment
        Index(
            "ux_liability_payments_transaction",
            "transaction_id",
            unique=True,
        ),
    )


class LiabilityRateChange(Base):
    """
    A floating rate change of a (reducing balance) loan - e.g. the bank
    passing on a repo rate change. From effective_date on, interest is
    charged at interest_rate; payments before it keep the old rate.

    adjustment TENURE: the EMI stays, the loan ends sooner / later.
    adjustment EMI: the EMI becomes emi_amount (as per the lender letter,
    or calculated so the loan ends when it would have at the old rate).

    Database script: database/liability_rate_changes.sql
    """

    __tablename__ = "liability_rate_changes"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Deleting a liability removes its rate changes
    liability_id = Column(
        UUID(as_uuid=True),
        ForeignKey("liabilities.id", ondelete="CASCADE"),
        nullable=False,
    )

    effective_date = Column(
        Date,
        nullable=False,
    )

    # % per annum from effective_date on
    interest_rate = Column(
        Numeric(6, 3),
        nullable=False,
    )

    # TENURE / EMI
    adjustment = Column(
        String(20),
        nullable=False,
        default="TENURE",
    )

    # The new EMI - EMI adjustment only
    emi_amount = Column(
        Numeric(18, 2),
    )

    remarks = Column(
        Text,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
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

    liability = relationship("Liability", back_populates="rate_changes")

    __table_args__ = (
        # One rate change per date (also serves lookups by liability)
        Index(
            "ux_liability_rate_changes_date",
            "liability_id",
            "effective_date",
            unique=True,
        ),
    )


# Registers the models the relationships above point to (Transaction,
# RecurringTransaction, ...) so they resolve even when only this module is
# imported.
from app.models import models  # noqa: E402,F401
