from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.constants.budget import (
    DEFAULT_ALERT_PERCENTAGE,
    BudgetPeriodType,
    BudgetStatus,
)


def round_money(value) -> Decimal:
    return Decimal(value).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def strip_optional_text(value):
    if value is None:
        return value
    value = value.strip()
    return value or None


# --------------------------------------------
# Budget item (planned amount of a category / sub category)
# --------------------------------------------

class BudgetItemBase(BaseModel):
    category_id: int
    # Empty = the whole category (all its sub categories)
    subcategory_id: Optional[int] = None
    # Planned spending per period - always positive
    amount: Decimal
    remarks: Optional[str] = None

    @field_validator("remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value):
        value = round_money(value)
        if value <= 0:
            raise ValueError("Amount must be greater than zero")
        return value


class BudgetItemCreate(BudgetItemBase):
    pass


# --------------------------------------------
# Base / Create / Update
# --------------------------------------------

class BudgetBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    period_type: str = BudgetPeriodType.MONTHLY
    start_date: date
    end_date: Optional[date] = None
    # Optional planned income per period - used for planned savings
    expected_income: Optional[Decimal] = Field(None, ge=0)
    alert_percentage: int = Field(DEFAULT_ALERT_PERCENTAGE, ge=1, le=100)
    remarks: Optional[str] = None
    items: list[BudgetItemCreate]

    @field_validator("name", "remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @field_validator("name")
    @classmethod
    def name_required(cls, value):
        if not value:
            raise ValueError("Name is required")
        return value

    @field_validator("period_type")
    @classmethod
    def validate_period_type(cls, value):
        if value not in BudgetPeriodType.ALL:
            raise ValueError(
                f"period_type must be one of {BudgetPeriodType.ALL}"
            )
        return value

    @field_validator("expected_income")
    @classmethod
    def validate_expected_income(cls, value):
        if value is None:
            return value
        return round_money(value)

    @model_validator(mode="after")
    def validate_budget(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("End date must be on or after start date")

        if not self.items:
            raise ValueError("At least one budget item is required")

        seen = set()
        whole_categories = set()
        split_categories = set()
        for item in self.items:
            key = (item.category_id, item.subcategory_id)
            if key in seen:
                raise ValueError(
                    "Each category / sub category can be added only once"
                )
            seen.add(key)

            if item.subcategory_id is None:
                whole_categories.add(item.category_id)
            else:
                split_categories.add(item.category_id)

        # Otherwise a transaction would be counted in both lines
        if whole_categories & split_categories:
            raise ValueError(
                "A category can be budgeted as a whole or by sub category, not both"
            )
        return self


class BudgetCreate(BudgetBase):
    pass


class BudgetUpdate(BudgetBase):
    pass


# --------------------------------------------
# Status change (archive / restore)
# --------------------------------------------

class BudgetStatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def validate_status(cls, value):
        if value not in BudgetStatus.ALL:
            raise ValueError(
                f"status must be one of {BudgetStatus.ALL}"
            )
        return value


# --------------------------------------------
# Period / totals (shared by budget, report and history)
# --------------------------------------------

class BudgetPeriod(BaseModel):
    # 0 = first period of the budget
    index: int
    start_date: date
    end_date: date
    label: str
    total_days: int
    # counted up to today (0 = not started, total_days = finished)
    days_elapsed: int
    days_remaining: int
    is_current: bool


class BudgetTotals(BaseModel):
    total_planned: Decimal = Decimal("0")
    total_spent: Decimal = Decimal("0")
    # negative = overspent
    total_remaining: Decimal = Decimal("0")
    percentage_used: Decimal = Decimal("0")
    # ON_TRACK / WARNING / EXCEEDED
    status: str
    # Spent in categories that are not part of the budget
    unbudgeted_spent: Decimal = Decimal("0")
    # Income received in categories that are not part of the budget
    actual_income: Decimal = Decimal("0")
    expected_income: Optional[Decimal] = None
    # expected_income - total_planned (empty without expected income)
    planned_savings: Optional[Decimal] = None
    # actual_income - total_spent - unbudgeted_spent
    actual_savings: Decimal = Decimal("0")
    on_track_count: int = 0
    warning_count: int = 0
    exceeded_count: int = 0


class BudgetPeriodSummary(BudgetTotals):
    period: BudgetPeriod


# --------------------------------------------
# Response
# --------------------------------------------

class BudgetItemResponse(BaseModel):
    id: UUID
    category_id: int
    subcategory_id: Optional[int] = None
    amount: Decimal
    remarks: Optional[str] = None
    # Joined from master data
    category_name: Optional[str] = None
    subcategory_name: Optional[str] = None


class BudgetResponse(BaseModel):
    # Stored
    id: UUID
    name: str
    period_type: str
    start_date: date
    end_date: Optional[date] = None
    expected_income: Optional[Decimal] = None
    alert_percentage: int
    status: str
    remarks: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    items: list[BudgetItemResponse] = []
    # Derived (calculated on read, never stored)
    items_count: int = 0
    total_planned: Decimal = Decimal("0")
    planned_savings: Optional[Decimal] = None
    # Budget vs actual of the period containing today.
    # Empty when the budget has not started yet / has ended.
    current_period: Optional[BudgetPeriodSummary] = None


# --------------------------------------------
# Report (budget vs actual of one period)
# --------------------------------------------

class BudgetReportItem(BaseModel):
    # Budget item id
    id: UUID
    category_id: int
    category_name: Optional[str] = None
    subcategory_id: Optional[int] = None
    subcategory_name: Optional[str] = None
    planned_amount: Decimal
    # Net spending - refunds credited to the category reduce it
    spent_amount: Decimal
    # negative = overspent
    remaining_amount: Decimal
    percentage_used: Decimal
    # Spending at the current pace by the end of the period
    # (empty when the period has not started)
    projected_spent: Optional[Decimal] = None
    # ON_TRACK / WARNING / EXCEEDED
    status: str
    remarks: Optional[str] = None


class BudgetReportResponse(BudgetTotals):
    budget_id: UUID
    budget_name: str
    period_type: str
    alert_percentage: int
    period: BudgetPeriod
    has_previous: bool
    has_next: bool
    items: list[BudgetReportItem] = []


# --------------------------------------------
# History (totals of the last N periods)
# --------------------------------------------

class BudgetHistoryResponse(BaseModel):
    budget_id: UUID
    budget_name: str
    period_type: str
    # oldest first
    periods: list[BudgetPeriodSummary] = []


# --------------------------------------------
# Suggestions (average past spending -> planned amounts)
# --------------------------------------------

class BudgetSuggestionSubCategory(BaseModel):
    subcategory_id: Optional[int] = None
    subcategory_name: Optional[str] = None
    total_spent: Decimal
    suggested_amount: Decimal


class BudgetSuggestionCategory(BaseModel):
    category_id: int
    category_name: Optional[str] = None
    total_spent: Decimal
    # Average spending per budget period
    suggested_amount: Decimal
    subcategories: list[BudgetSuggestionSubCategory] = []


class BudgetSuggestionResponse(BaseModel):
    # Past months the average is based on
    start_date: date
    end_date: date
    months: int
    period_type: str
    categories: list[BudgetSuggestionCategory] = []
