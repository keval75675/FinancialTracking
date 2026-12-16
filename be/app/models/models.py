from xmlrpc.client import Boolean, DateTime
from sqlalchemy import Column, Integer, String, Date, Numeric, ForeignKey, Text, DateTime, Boolean, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.database import Base
from datetime import datetime

class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True)
    txn_date = Column(Date)
    description = Column(Text)
    amount = Column(Numeric)
    type_id = Column(Integer, ForeignKey("types.id"))
    category_id = Column(Integer, ForeignKey("categories.id"))
    subcategory_id = Column(Integer, ForeignKey("subcategories.id"))
    account_id = Column(Integer, ForeignKey("accounts.id"))
    user_id = Column(Integer, ForeignKey("users.id"))
    # 🔥 RELATIONS
    type = relationship("Type")
    category = relationship("Category")
    subcategory = relationship("SubCategory")
    account = relationship("Account")
    hash = Column(Text)
    # 🔥 SPLIT
    # A transaction split across several categories / sub categories is
    # stored as one row per part. All parts share the same split_group_id
    # (UUID string) and their amounts add up to the original amount, so
    # reports, filters and account balances keep working unchanged.
    split_group_id = Column(String(36), nullable=True, index=True)
    # 🔥 RECURRING
    # Set when the row was posted automatically from a recurring
    # transaction. recurring_occurrence_date is the schedule date the row
    # was posted for (txn_date may be edited later, this never changes).
    # The pair is unique (also serves lookups by recurring_transaction_id),
    # so one occurrence can never be posted twice.
    recurring_transaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey("recurring_transactions.id", ondelete="SET NULL"),
        nullable=True
    )
    recurring_occurrence_date = Column(Date, nullable=True)
    recurring_transaction = relationship("RecurringTransaction")

    __table_args__ = (
        Index(
            "ux_transactions_recurring_occurrence",
            "recurring_transaction_id",
            "recurring_occurrence_date",
            unique=True
        ),
        # Budget vs actual / dashboard read one user's transactions by date
        # (database/budget_planning.sql)
        Index(
            "ix_transactions_user_date",
            "user_id",
            "txn_date"
        ),
    )

class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True)

    name = Column(String(100))

    type_id = Column(
        Integer,
        ForeignKey("types.id")
    )
    type = relationship("Type")
    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow
    )
    include_in_reports = Column(
        Boolean,
        nullable=False,
        default=True
    )


class SubCategory(Base):
    __tablename__ = "subcategories"

    id = Column(Integer, primary_key=True)

    name = Column(String(100))

    category_id = Column(
        Integer,
        ForeignKey("categories.id")
    )
    category = relationship("Category")
    keywords = Column(Text)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True
    )


class Account(Base):
    __tablename__ = "accounts"

    id = Column(Integer, primary_key=True)
    name = Column(String(100))
    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True
    )
    created_at = Column(
        DateTime,
        default=datetime.utcnow
    )
    opening_balance = Column(
        Numeric(18,2),
        default=0
    )

    current_balance = Column(
        Numeric(18,2),
        default=0
    )


class Type(Base):
    __tablename__ = "types"

    id = Column(Integer, primary_key=True)
    name = Column(String(100))

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True
    )

    is_system = Column(
        Boolean,
        default=True
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow
    )

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True)
    password_hash = Column(String)
    first_name = Column(String(100))
    last_name = Column(String(100))
    mobile = Column(String(20))
    currency = Column(String(10), default="INR")
    financial_year_start_month = Column(
        Integer,
        default=4
    )
    is_active = Column(
        Boolean,
        default=True
    )

class CategorizationLearning(Base):
    __tablename__ = "categorization_learning"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False)
    merchant_name = Column(String(200))
    category_id = Column(Integer)
    subcategory_id = Column(Integer)
    usage_count = Column(Integer, default=1)
    # created_at = Column(DateTime)

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(
        Integer,
        primary_key=True
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )
    token = Column(
        String(500),
        nullable=False
    )
    expires_at = Column(
        DateTime,
        nullable=False
    )
    created_at = Column(
        DateTime,
        default=datetime.utcnow
    )

# Registers RecurringTransaction so Transaction.recurring_transaction
# resolves even when only this module is imported.
from app.models.recurring_transaction import RecurringTransaction  # noqa: E402,F401
