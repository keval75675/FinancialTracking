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


class Budget(Base):
    """
    Budget plan - how much the user plans to spend per category in every
    period (month / quarter / half year / year).

    Only the plan is stored. Actual spending is always calculated from the
    `transactions` table for the requested period, so editing / splitting /
    deleting a transaction is reflected immediately.

    Database script: database/budget_planning.sql
    """

    __tablename__ = "budgets"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Friendly label, e.g. "Household Budget", "FY 2025-26"
    name = Column(
        String(150),
        nullable=False,
    )

    # MONTHLY / QUARTERLY / HALF_YEARLY / YEARLY
    period_type = Column(
        String(20),
        nullable=False,
        default="MONTHLY",
    )

    # Periods are anchored on start_date: a MONTHLY budget starting on the
    # 25th runs 25th -> 24th of the next month (salary cycle), a YEARLY
    # budget starting 1 Apr follows the financial year.
    start_date = Column(
        Date,
        nullable=False,
    )

    # Optional end. The last period is cut off at this date.
    end_date = Column(
        Date,
    )

    # Optional planned income per period - used for planned savings
    expected_income = Column(
        Numeric(18, 2),
    )

    # Items are flagged WARNING once this % of the planned amount is spent
    alert_percentage = Column(
        Integer,
        nullable=False,
        default=80,
    )

    # ACTIVE / ARCHIVED
    status = Column(
        String(20),
        nullable=False,
        default="ACTIVE",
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

    items = relationship(
        "BudgetItem",
        back_populates="budget",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        # Budget names are unique per user (case-insensitive)
        Index(
            "ux_budgets_user_name",
            "user_id",
            func.lower(name),
            unique=True,
        ),
    )


class BudgetItem(Base):
    """
    Planned amount of one category (or one sub category) per budget period.

    subcategory_id empty = the whole category (all its sub categories).
    A category is budgeted either as a whole or by sub category - never
    both - so no transaction is counted twice.
    """

    __tablename__ = "budget_items"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    budget_id = Column(
        UUID(as_uuid=True),
        ForeignKey("budgets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Deleting a category / sub category removes its budget lines
    category_id = Column(
        Integer,
        ForeignKey("categories.id", ondelete="CASCADE"),
        nullable=False,
    )

    subcategory_id = Column(
        Integer,
        ForeignKey("subcategories.id", ondelete="CASCADE"),
    )

    # Planned spending per period - always positive
    amount = Column(
        Numeric(18, 2),
        nullable=False,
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

    budget = relationship("Budget", back_populates="items")
    category = relationship("Category")
    subcategory = relationship("SubCategory")

    __table_args__ = (
        # One line per category / sub category in a budget. COALESCE makes
        # "whole category" (NULL sub category) unique as well.
        Index(
            "ux_budget_items_category",
            "budget_id",
            "category_id",
            func.coalesce(subcategory_id, 0),
            unique=True,
        ),
    )
