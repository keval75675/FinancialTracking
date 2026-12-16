from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.constants.recurring_transaction import (
    DEFAULT_PREVIEW_COUNT,
    MAX_INTERVAL_COUNT,
    MAX_PREVIEW_COUNT,
    RecurringFrequency,
    RecurringStatus,
)


# --------------------------------------------
# Schedule (shared by create / update / preview)
# --------------------------------------------

class RecurringScheduleBase(BaseModel):
    frequency: str = RecurringFrequency.MONTHLY
    # Repeat every N periods (every 2 weeks, every 3 months, ...)
    interval_count: int = Field(1, ge=1, le=MAX_INTERVAL_COUNT)
    # Month based frequencies only. 31 = last day of every month.
    day_of_month: Optional[int] = Field(None, ge=1, le=31)
    # WEEKLY only. 0 = Monday ... 6 = Sunday
    day_of_week: Optional[int] = Field(None, ge=0, le=6)
    start_date: date
    end_date: Optional[date] = None
    max_occurrences: Optional[int] = Field(None, ge=1)

    @field_validator("frequency")
    @classmethod
    def validate_frequency(cls, value):
        if value not in RecurringFrequency.ALL:
            raise ValueError(
                f"frequency must be one of {RecurringFrequency.ALL}"
            )
        return value

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("End date must be on or after start date")

        # Settings that do not apply to the chosen frequency are cleared
        # so switching frequency in the UI never leaves stale values behind.
        if self.frequency != RecurringFrequency.WEEKLY:
            self.day_of_week = None
        if self.frequency not in RecurringFrequency.MONTHS_PER_PERIOD:
            self.day_of_month = None
        return self


# --------------------------------------------
# Base / Create / Update
# --------------------------------------------

class RecurringTransactionBase(RecurringScheduleBase):
    name: str = Field(..., min_length=1, max_length=150)
    description: Optional[str] = None
    # negative = expense / money out, positive = income / money in
    amount: Decimal
    type_id: int
    category_id: int
    subcategory_id: Optional[int] = None
    account_id: int
    remarks: Optional[str] = None

    @field_validator("name", "description", "remarks")
    @classmethod
    def strip_text(cls, value):
        if value is None:
            return value
        value = value.strip()
        return value or None

    @field_validator("name")
    @classmethod
    def name_required(cls, value):
        if not value:
            raise ValueError("Name is required")
        return value

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value):
        value = Decimal(value).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
        if value == 0:
            raise ValueError("Amount must not be zero")
        return value


class RecurringTransactionCreate(RecurringTransactionBase):
    pass


class RecurringTransactionUpdate(RecurringTransactionBase):
    pass


# --------------------------------------------
# Status change (pause / resume)
# --------------------------------------------

class RecurringTransactionStatusUpdate(BaseModel):
    status: str
    # On resume: True = occurrences missed while paused are skipped and the
    # schedule continues from today; False = they are still posted.
    skip_missed: bool = True

    @field_validator("status")
    @classmethod
    def validate_status(cls, value):
        if value not in RecurringStatus.USER_SETTABLE:
            raise ValueError(
                f"status must be one of {RecurringStatus.USER_SETTABLE}"
            )
        return value


# --------------------------------------------
# Response
# --------------------------------------------

class RecurringTransactionResponse(BaseModel):
    # Stored
    id: UUID
    name: str
    description: Optional[str] = None
    amount: Decimal
    type_id: int
    category_id: int
    subcategory_id: Optional[int] = None
    account_id: int
    frequency: str
    interval_count: int
    day_of_month: Optional[int] = None
    day_of_week: Optional[int] = None
    start_date: date
    end_date: Optional[date] = None
    max_occurrences: Optional[int] = None
    status: str
    next_run_date: Optional[date] = None
    last_run_date: Optional[date] = None
    occurrences_count: int
    remarks: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    # Joined from master data
    type_name: Optional[str] = None
    category_name: Optional[str] = None
    subcategory_name: Optional[str] = None
    account_name: Optional[str] = None
    # Derived (calculated on read, never stored)
    remaining_occurrences: Optional[int] = None
    # EMI auto-pay of a loan - posts the EMI of every date, managed from the loan
    liability_id: Optional[UUID] = None
    liability_name: Optional[str] = None


# --------------------------------------------
# Schedule preview (nothing saved)
# --------------------------------------------

class RecurringSchedulePreviewRequest(RecurringScheduleBase):
    count: int = Field(DEFAULT_PREVIEW_COUNT, ge=1, le=MAX_PREVIEW_COUNT)
    # Editing a recurring transaction that already posted occurrences:
    # only dates after its last run date, limited by what is left of
    # max_occurrences.
    after: Optional[date] = None
    occurrences_count: int = Field(0, ge=0)


class RecurringSchedulePreviewResponse(BaseModel):
    next_run_date: Optional[date] = None
    dates: list[date]


# --------------------------------------------
# Posting run (due occurrences -> transactions)
# --------------------------------------------

class RecurringProcessItemResult(BaseModel):
    recurring_transaction_id: UUID
    name: str
    transactions_created: int = 0
    # schedule dates posted in this run
    posted_dates: list[date] = []
    amount_posted: Decimal = Decimal("0")
    status: Optional[str] = None
    next_run_date: Optional[date] = None
    # set when posting failed - nothing was posted for this item
    error: Optional[str] = None


class RecurringProcessResponse(BaseModel):
    run_date: date
    recurring_processed: int = 0
    transactions_created: int = 0
    completed_count: int = 0
    failed_count: int = 0
    items: list[RecurringProcessItemResult] = []


# --------------------------------------------
# Calendar (posted + upcoming occurrences in a date range)
# --------------------------------------------

class RecurringCalendarOccurrence(BaseModel):
    # schedule date the occurrence belongs to
    date: date
    recurring_transaction_id: UUID
    name: str
    # POSTED: actual amount of the posted transaction (split: group total)
    amount: Decimal
    # POSTED / DUE / SCHEDULED / PAUSED
    status: str
    frequency: str
    category_name: Optional[str] = None
    subcategory_name: Optional[str] = None
    account_name: Optional[str] = None
    # POSTED only
    transaction_id: Optional[int] = None
    txn_date: Optional[date] = None


class RecurringCalendarResponse(BaseModel):
    start_date: date
    end_date: date
    occurrences: list[RecurringCalendarOccurrence] = []
