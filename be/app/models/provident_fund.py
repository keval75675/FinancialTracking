import uuid

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class ProvidentFund(Base):
    """
    An EPF member id (one per employer) or a PPF account - always linked to
    an investment account.

    Only the account details are stored here and the passbook in
    ProvidentFundEntry. The balance, interest (calculated / accrued), PPF
    maturity and yearly deposit checks are derived on read - see
    app/utils/provident_fund_calculator.py and
    ProvidentFundService.map_provident_fund.

    Database script: database/provident_fund.sql
    """

    __tablename__ = "provident_fund_accounts"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # No cascade - an investment account with funds cannot be deleted
    investment_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey("investment_accounts.id"),
        nullable=False,
    )

    # EPF / PPF
    scheme_type = Column(
        String(10),
        nullable=False,
    )

    # Friendly label, e.g. "EPF - Infosys", "SBI PPF"
    name = Column(
        String(150),
        nullable=False,
    )

    # EPF: member id; PPF: account number
    account_number = Column(
        String(100),
    )

    # EPF only: Universal Account Number (12 digits)
    uan = Column(
        String(12),
    )

    # EPF: employer / establishment; PPF: bank / post office
    institution_name = Column(
        String(150),
    )

    # EPF: EPFO regional office; PPF: branch
    branch = Column(
        String(150),
    )

    # EPF: date of joining; PPF: opening date (drives the maturity)
    opening_date = Column(
        Date,
        nullable=False,
    )

    # PPF only: 5 year extensions after maturity
    extension_blocks = Column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )

    # PPF only: the current extension allows deposits
    extension_with_contribution = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    nominee = Column(
        String(150),
    )

    # ACTIVE / INACTIVE / CLOSED
    status = Column(
        String(20),
        nullable=False,
        default="ACTIVE",
        server_default=text("'ACTIVE'"),
    )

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

    entries = relationship(
        "ProvidentFundEntry",
        back_populates="provident_fund",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_provident_fund_accounts_user_id", "user_id"),
        Index("ix_provident_fund_accounts_investment_account_id", "investment_account_id"),
        # Names are unique per user (case-insensitive)
        Index(
            "ux_provident_fund_accounts_user_name",
            "user_id",
            func.lower(name),
            unique=True,
        ),
        # Member id / PPF account number once per user and scheme
        Index(
            "ux_provident_fund_accounts_number",
            "user_id",
            "scheme_type",
            func.lower(account_number),
            unique=True,
        ),
    )


class ProvidentFundEntry(Base):
    """
    One passbook line: opening balance, contribution, interest of a
    financial year, withdrawal, transfer in / out. amount is always
    positive, the type gives the direction.

    EPF: employee / employer / VPF shares are optional (all empty or adding
    up to amount). pension_share (EPS) is information only - never part of
    amount or the balance.

    INTEREST: interest_fy is the financial year (2024 = FY 2024-25); the
    entry replaces the calculated interest of that year.
    """

    __tablename__ = "provident_fund_entries"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Deleting an account removes its entries
    provident_fund_id = Column(
        UUID(as_uuid=True),
        ForeignKey("provident_fund_accounts.id", ondelete="CASCADE"),
        nullable=False,
    )

    entry_date = Column(
        Date,
        nullable=False,
    )

    # OPENING_BALANCE / CONTRIBUTION / INTEREST / WITHDRAWAL /
    # TRANSFER_IN / TRANSFER_OUT
    entry_type = Column(
        String(20),
        nullable=False,
        default="CONTRIBUTION",
        server_default=text("'CONTRIBUTION'"),
    )

    amount = Column(
        Numeric(18, 2),
        nullable=False,
    )

    employee_share = Column(
        Numeric(18, 2),
    )

    employer_share = Column(
        Numeric(18, 2),
    )

    vpf_share = Column(
        Numeric(18, 2),
    )

    pension_share = Column(
        Numeric(18, 2),
    )

    # EPF contributions: salary month (1st of the month)
    wage_month = Column(
        Date,
    )

    # INTEREST only: financial year by its starting year
    interest_fy = Column(
        Integer,
    )

    # Optional link to the bank transaction (PPF deposit / payout).
    # Deleting the transaction keeps the entry and clears the link.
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

    provident_fund = relationship("ProvidentFund", back_populates="entries")
    transaction = relationship("Transaction")

    __table_args__ = (
        Index("ix_provident_fund_entries_fund_date", "provident_fund_id", "entry_date"),
        Index("ix_provident_fund_entries_user_date", "user_id", "entry_date"),
        # One opening balance per account
        Index(
            "ux_provident_fund_entries_opening",
            "provident_fund_id",
            unique=True,
            postgresql_where=text("entry_type = 'OPENING_BALANCE'"),
            sqlite_where=text("entry_type = 'OPENING_BALANCE'"),
        ),
        # One interest entry per account and financial year
        Index(
            "ux_provident_fund_entries_interest_fy",
            "provident_fund_id",
            "interest_fy",
            unique=True,
        ),
        # A transaction is linked to one entry at most
        Index(
            "ux_provident_fund_entries_transaction",
            "transaction_id",
            unique=True,
        ),
    )


class ProvidentFundInterestRate(Base):
    """
    Interest rate of a scheme from effective_from on (until the next row).
    EPF: per financial year (1 April); PPF: per quarter.

    user_id empty = official rate (seeded by database/provident_fund.sql).
    user_id set = the user's own rate - replaces the official rate of the
    same date for that user.
    """

    __tablename__ = "provident_fund_interest_rates"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    scheme_type = Column(
        String(10),
        nullable=False,
    )

    effective_from = Column(
        Date,
        nullable=False,
    )

    interest_rate = Column(
        Numeric(6, 3),
        nullable=False,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
    )

    remarks = Column(
        Text,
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

    __table_args__ = (
        # One official rate per scheme and date, one own rate per user,
        # scheme and date
        Index(
            "ux_provident_fund_interest_rates_period",
            "scheme_type",
            "effective_from",
            func.coalesce(user_id, 0),
            unique=True,
        ),
    )


# Registers the models the relationships above point to (Transaction,
# InvestmentAccount, ...) so they resolve even when only this module is
# imported.
from app.models import models  # noqa: E402,F401
from app.models import investment_account  # noqa: E402,F401
from app.models import investment_master  # noqa: E402,F401
from app.models import investment_transaction  # noqa: E402,F401
