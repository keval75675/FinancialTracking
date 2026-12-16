import uuid

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class FixedDeposit(Base):

    __tablename__ = "fixed_deposits"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    investment_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey("investment_accounts.id"),
        nullable=False,
    )

    # Friendly label, e.g. "SBI Tax Saver FD"
    name = Column(
        String(150),
        nullable=False,
    )

    # Bank / institution where the FD is booked
    bank_name = Column(
        String(150),
    )

    branch = Column(
        String(150),
    )

    # FD receipt / deposit account number
    fd_number = Column(
        String(100),
    )

    principal_amount = Column(
        Numeric(18, 2),
        nullable=False,
        default=0,
    )

    # % per annum
    interest_rate = Column(
        Numeric(6, 3),
        nullable=False,
        default=0,
    )

    tenure_months = Column(
        Integer,
        nullable=False,
        default=0,
    )

    tenure_days = Column(
        Integer,
        nullable=False,
        default=0,
    )

    # MONTHLY / QUARTERLY / HALF_YEARLY / YEARLY / SIMPLE
    compounding_frequency = Column(
        String(20),
        nullable=False,
        default="QUARTERLY",
    )

    # CUMULATIVE / MONTHLY / QUARTERLY / HALF_YEARLY / YEARLY
    interest_payout = Column(
        String(20),
        nullable=False,
        default="CUMULATIVE",
    )

    # maturity_date / maturity_amount / total_interest are NOT stored -
    # they are derived from start_date, tenure, principal and rate
    # (see app/utils/fd_calculator.py and FixedDepositService.map_fixed_deposit)
    start_date = Column(
        Date,
        nullable=False,
    )

    auto_renew = Column(
        Boolean,
        nullable=False,
        default=False,
    )

    nominee = Column(
        String(150),
    )

    # ACTIVE / MATURED / CLOSED / RENEWED
    status = Column(
        String(20),
        nullable=False,
        default="ACTIVE",
    )

    # Filled when the FD is matured / closed prematurely
    closed_date = Column(
        Date,
    )

    closed_amount = Column(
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

    investment_account = relationship("InvestmentAccount")
