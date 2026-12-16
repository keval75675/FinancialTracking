from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from dateutil.relativedelta import relativedelta
from pydantic import BaseModel, Field, field_validator, model_validator

from app.constants.liability import (
    MAX_TENURE_MONTHS,
    InterestType,
    LiabilityPaymentType,
    LiabilityStatus,
    LiabilityType,
    RateAdjustment,
)
from app.utils.liability_calculator import money, validate_emi


def strip_optional_text(value):
    if value is None:
        return value
    value = value.strip()
    return value or None


def round_rate(value) -> Decimal:
    """Interest rate is stored with 3 decimals (NUMERIC(6, 3))."""
    return Decimal(str(value)).quantize(
        Decimal("0.001"),
        rounding=ROUND_HALF_UP,
    )


def default_first_emi_date(start_date: date) -> date:
    """First EMI is due one month after the disbursement by default."""
    return start_date + relativedelta(months=1)


# --------------------------------------------
# Base / Create / Update
# --------------------------------------------

class LiabilityBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    liability_type: str
    lender_name: Optional[str] = Field(None, max_length=150)
    account_number: Optional[str] = Field(None, max_length=100)
    principal_amount: Decimal = Field(..., gt=0)
    # % per annum. 0 = interest free
    interest_rate: Decimal = Field(Decimal("0"), ge=0, le=100)
    interest_type: str = InterestType.REDUCING
    start_date: date
    # EMI schedule - leave tenure and EMI empty when there is no fixed
    # schedule (e.g. money borrowed from a friend)
    tenure_months: Optional[int] = Field(None, ge=1, le=MAX_TENURE_MONTHS)
    # Empty = one month after start_date
    first_emi_date: Optional[date] = None
    # EMI as per the lender. Empty = calculated from principal, rate and tenure
    emi_amount: Optional[Decimal] = Field(None, gt=0)
    remarks: Optional[str] = None

    @field_validator("name", "lender_name", "account_number", "remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @field_validator("name")
    @classmethod
    def name_required(cls, value):
        if not value:
            raise ValueError("Name is required")
        return value

    @field_validator("liability_type")
    @classmethod
    def validate_liability_type(cls, value):
        if value not in LiabilityType.ALL:
            raise ValueError(
                f"liability_type must be one of {LiabilityType.ALL}"
            )
        return value

    @field_validator("interest_type")
    @classmethod
    def validate_interest_type(cls, value):
        if value not in InterestType.ALL:
            raise ValueError(
                f"interest_type must be one of {InterestType.ALL}"
            )
        return value

    @field_validator("interest_rate")
    @classmethod
    def validate_interest_rate(cls, value):
        return round_rate(value)

    @field_validator("principal_amount", "emi_amount")
    @classmethod
    def round_amount(cls, value):
        if value is None:
            return value
        value = money(value)
        if value <= 0:
            raise ValueError("Amount must be greater than zero")
        return value

    @model_validator(mode="after")
    def validate_schedule(self):
        has_schedule = self.tenure_months is not None or self.emi_amount is not None

        # A first EMI date without a schedule would be a stale value
        if not has_schedule:
            self.first_emi_date = None
            return self

        if self.first_emi_date is None:
            self.first_emi_date = default_first_emi_date(self.start_date)
        elif self.first_emi_date < self.start_date:
            raise ValueError("First EMI date must be on or after start date")

        if self.emi_amount is not None:
            validate_emi(
                self.principal_amount,
                self.interest_rate,
                self.interest_type,
                self.emi_amount,
            )
        return self


class LiabilityCreate(LiabilityBase):
    pass


class LiabilityUpdate(LiabilityBase):
    pass


# --------------------------------------------
# Status change (close / reopen)
# --------------------------------------------

class LiabilityStatusUpdate(BaseModel):
    status: str
    # CLOSED only. Empty = today
    closed_date: Optional[date] = None
    remarks: Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value):
        if value not in LiabilityStatus.ALL:
            raise ValueError(
                f"status must be one of {LiabilityStatus.ALL}"
            )
        return value

    @field_validator("remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)


# --------------------------------------------
# EMI auto-pay (recurring transaction posting the EMIs)
# --------------------------------------------

class LiabilityAutoPayBase(BaseModel):
    # where the EMI is debited / how the posted transactions are categorised
    account_id: int
    type_id: int
    category_id: int
    subcategory_id: Optional[int] = None
    # of the posted transactions - empty = "EMI - <liability name>"
    description: Optional[str] = None
    remarks: Optional[str] = None

    @field_validator("description", "remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)


class LiabilityAutoPayCreate(LiabilityAutoPayBase):
    # first date EMIs are posted for - empty = today (EMIs due before are
    # not posted: they are recorded manually / already paid)
    start_date: Optional[date] = None


class LiabilityAutoPayUpdate(LiabilityAutoPayBase):
    # only while nothing has been posted yet
    start_date: Optional[date] = None


class LiabilityAutoPayResponse(BaseModel):
    recurring_transaction_id: UUID
    name: str
    description: Optional[str] = None
    # ACTIVE / PAUSED / COMPLETED (of the recurring transaction)
    status: str
    account_id: int
    account_name: Optional[str] = None
    type_id: int
    type_name: Optional[str] = None
    category_id: int
    category_name: Optional[str] = None
    subcategory_id: Optional[int] = None
    subcategory_name: Optional[str] = None
    start_date: date
    day_of_month: Optional[int] = None
    next_run_date: Optional[date] = None
    last_run_date: Optional[date] = None
    # EMIs posted so far
    occurrences_count: int = 0
    # EMI the next run posts (rate changes / the smaller last EMI applied)
    next_amount: Optional[Decimal] = None
    remarks: Optional[str] = None


# --------------------------------------------
# Response
# --------------------------------------------

class LiabilityResponse(BaseModel):
    # Stored
    id: UUID
    name: str
    liability_type: str
    lender_name: Optional[str] = None
    account_number: Optional[str] = None
    principal_amount: Decimal
    interest_rate: Decimal
    interest_type: str
    start_date: date
    tenure_months: Optional[int] = None
    first_emi_date: Optional[date] = None
    emi_amount: Optional[Decimal] = None
    status: str
    closed_date: Optional[date] = None
    remarks: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    # Derived (calculated on read, never stored)
    # --- floating rate: interest_rate is the rate the loan was taken at
    current_interest_rate: Decimal
    rate_changes_count: int = 0
    # --- schedule as per the loan terms (empty without a schedule)
    has_schedule: bool
    # EMI in force today (after rate changes that revised it)
    monthly_emi: Optional[Decimal] = None
    # EMI the loan was taken with: emi_amount, or calculated from
    # principal, rate and tenure
    original_emi: Optional[Decimal] = None
    end_date: Optional[date] = None
    total_interest: Optional[Decimal] = None
    total_payable: Optional[Decimal] = None
    # --- payments
    payments_count: int = 0
    emi_paid_count: int = 0
    total_paid: Decimal = Decimal("0")
    principal_paid: Decimal = Decimal("0")
    interest_paid: Decimal = Decimal("0")
    charges_paid: Decimal = Decimal("0")
    last_payment_date: Optional[date] = None
    outstanding_principal: Decimal
    # principal repaid, % of principal_amount
    progress_percentage: Decimal = Decimal("0")
    is_fully_paid: bool = False
    # --- what is left, at the rate / EMI in force on every due date
    # (empty without a schedule)
    next_due_date: Optional[date] = None
    days_to_next_due: Optional[int] = None
    overdue_emis: int = 0
    is_overdue: bool = False
    is_due_soon: bool = False
    remaining_emis: Optional[int] = None
    remaining_interest: Optional[Decimal] = None
    projected_end_date: Optional[date] = None
    # --- EMI auto-pay (empty = off)
    auto_pay: Optional[LiabilityAutoPayResponse] = None


class LiabilityTypeSummary(BaseModel):
    liability_type: str
    count: int = 0
    total_outstanding: Decimal = Decimal("0")
    total_monthly_emi: Decimal = Decimal("0")


class LiabilitySummaryResponse(BaseModel):
    total_liabilities: int = 0
    active_count: int = 0
    closed_count: int = 0
    overdue_count: int = 0
    due_soon_count: int = 0
    # Amounts below cover ACTIVE liabilities only
    total_principal: Decimal = Decimal("0")
    total_outstanding: Decimal = Decimal("0")
    total_paid: Decimal = Decimal("0")
    total_principal_paid: Decimal = Decimal("0")
    total_interest_paid: Decimal = Decimal("0")
    total_charges_paid: Decimal = Decimal("0")
    total_monthly_emi: Decimal = Decimal("0")
    total_remaining_interest: Decimal = Decimal("0")
    # weighted by the outstanding principal
    average_interest_rate: Decimal = Decimal("0")
    by_type: list[LiabilityTypeSummary] = []


# --------------------------------------------
# Repayment schedule
# --------------------------------------------

class LiabilityScheduleRow(BaseModel):
    instalment_number: int
    due_date: date
    # % p.a. in force on the due date
    interest_rate: Decimal
    opening_balance: Decimal
    emi_amount: Decimal
    interest_amount: Decimal
    principal_amount: Decimal
    closing_balance: Decimal


class LiabilityScheduleResponse(BaseModel):
    liability_id: UUID
    name: str
    outstanding_principal: Decimal
    monthly_emi: Decimal
    # Remaining instalments at the current EMI
    instalments: int = 0
    total_interest: Decimal = Decimal("0")
    total_payable: Decimal = Decimal("0")
    end_date: Optional[date] = None
    rows: list[LiabilityScheduleRow] = []


# --------------------------------------------
# Calculator (preview without saving)
# --------------------------------------------

class LiabilityCalculateRequest(BaseModel):
    principal_amount: Decimal = Field(..., gt=0)
    interest_rate: Decimal = Field(Decimal("0"), ge=0, le=100)
    interest_type: str = InterestType.REDUCING
    tenure_months: int = Field(..., ge=1, le=MAX_TENURE_MONTHS)
    start_date: date
    # Empty = one month after start_date
    first_emi_date: Optional[date] = None

    @field_validator("interest_type")
    @classmethod
    def validate_interest_type(cls, value):
        if value not in InterestType.ALL:
            raise ValueError(
                f"interest_type must be one of {InterestType.ALL}"
            )
        return value

    @field_validator("interest_rate")
    @classmethod
    def validate_interest_rate(cls, value):
        return round_rate(value)

    @model_validator(mode="after")
    def validate_first_emi_date(self):
        if self.first_emi_date is None:
            self.first_emi_date = default_first_emi_date(self.start_date)
        elif self.first_emi_date < self.start_date:
            raise ValueError("First EMI date must be on or after start date")
        return self


class LiabilityCalculateResponse(BaseModel):
    emi_amount: Decimal
    instalments: int
    total_interest: Decimal
    total_payable: Decimal
    first_emi_date: date
    end_date: date
    rows: list[LiabilityScheduleRow] = []


# --------------------------------------------
# Payments
# --------------------------------------------

class LiabilityPaymentBase(BaseModel):
    payment_date: date
    payment_type: str = LiabilityPaymentType.EMI
    # Total paid - always positive
    amount: Decimal
    # Optional split as per the lender statement - both or neither.
    # Empty = EMI: interest for the month, the rest is principal;
    # PREPAYMENT: all principal. Ignored for CHARGES.
    principal_component: Optional[Decimal] = Field(None, ge=0)
    interest_component: Optional[Decimal] = Field(None, ge=0)
    # Optional link to the (money out) transaction the payment was made with
    transaction_id: Optional[int] = None
    remarks: Optional[str] = None

    @field_validator("remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @field_validator("payment_type")
    @classmethod
    def validate_payment_type(cls, value):
        if value not in LiabilityPaymentType.ALL:
            raise ValueError(
                f"payment_type must be one of {LiabilityPaymentType.ALL}"
            )
        return value

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value):
        value = money(value)
        if value <= 0:
            raise ValueError("Amount must be greater than zero")
        return value

    @field_validator("principal_component", "interest_component")
    @classmethod
    def round_component(cls, value):
        if value is None:
            return value
        return money(value)

    @model_validator(mode="after")
    def validate_split(self):
        # Charges never reduce the principal - a split does not apply
        if self.payment_type == LiabilityPaymentType.CHARGES:
            self.principal_component = None
            self.interest_component = None
            return self

        if (self.principal_component is None) != (self.interest_component is None):
            raise ValueError(
                "Enter both principal and interest components, or neither"
            )

        if (
            self.principal_component is not None
            and self.principal_component + self.interest_component != self.amount
        ):
            raise ValueError(
                "Principal and interest components must add up to the amount"
            )
        return self


class LiabilityPaymentCreate(LiabilityPaymentBase):
    pass


class LiabilityPaymentUpdate(LiabilityPaymentBase):
    pass


class LiabilityPaymentResponse(BaseModel):
    # Stored
    id: UUID
    liability_id: UUID
    payment_date: date
    payment_type: str
    amount: Decimal
    principal_component: Optional[Decimal] = None
    interest_component: Optional[Decimal] = None
    transaction_id: Optional[int] = None
    remarks: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    # Derived (calculated on read, never stored)
    principal_paid: Decimal
    interest_paid: Decimal
    charges_paid: Decimal
    # Outstanding principal right after this payment
    outstanding_after: Decimal
    # % p.a. in force on the payment date (the EMI interest was charged at)
    interest_rate: Decimal
    # True = split derived by the system, False = entered manually
    is_auto_split: bool
    # posted automatically by the EMI auto-pay
    is_auto_paid: bool = False
    # Joined from the linked transaction
    transaction_date: Optional[date] = None
    transaction_description: Optional[str] = None
    transaction_amount: Optional[Decimal] = None
    account_name: Optional[str] = None


# --------------------------------------------
# Record due EMIs (every unpaid instalment up to a date)
# --------------------------------------------

class LiabilityRecordDueRequest(BaseModel):
    # Empty / future = today
    up_to: Optional[date] = None


class LiabilityRecordDueResponse(BaseModel):
    payments_created: int = 0
    amount_recorded: Decimal = Decimal("0")
    payments: list[LiabilityPaymentResponse] = []
    liability: LiabilityResponse


# --------------------------------------------
# Rate changes (floating rate loans)
# --------------------------------------------

class LiabilityRateChangeBase(BaseModel):
    effective_date: date
    # new % p.a. from effective_date on
    interest_rate: Decimal = Field(..., ge=0, le=100)
    # TENURE: EMI unchanged, the loan ends sooner / later
    # EMI: EMI revised, the loan ends as planned
    adjustment: str = RateAdjustment.TENURE
    # EMI adjustment only: the new EMI as per the lender letter.
    # Empty = calculated from the outstanding principal on effective_date.
    emi_amount: Optional[Decimal] = Field(None, gt=0)
    remarks: Optional[str] = None

    @field_validator("remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @field_validator("interest_rate")
    @classmethod
    def validate_interest_rate(cls, value):
        return round_rate(value)

    @field_validator("adjustment")
    @classmethod
    def validate_adjustment(cls, value):
        if value not in RateAdjustment.ALL:
            raise ValueError(
                f"adjustment must be one of {RateAdjustment.ALL}"
            )
        return value

    @field_validator("emi_amount")
    @classmethod
    def round_emi(cls, value):
        if value is None:
            return value
        value = money(value)
        if value <= 0:
            raise ValueError("EMI must be greater than zero")
        return value

    @model_validator(mode="after")
    def clear_emi(self):
        # the EMI stays as it is - a stale value would be misleading
        if self.adjustment == RateAdjustment.TENURE:
            self.emi_amount = None
        return self


class LiabilityRateChangeCreate(LiabilityRateChangeBase):
    pass


class LiabilityRateChangeUpdate(LiabilityRateChangeBase):
    pass


class LiabilityRateChangeResponse(BaseModel):
    # Stored
    id: UUID
    liability_id: UUID
    effective_date: date
    interest_rate: Decimal
    adjustment: str
    emi_amount: Optional[Decimal] = None
    remarks: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    # Derived
    # rate in force the day before (loan rate or the previous change)
    previous_interest_rate: Decimal
    # EMI in force the day before / from effective_date on
    previous_emi: Optional[Decimal] = None
    new_emi: Optional[Decimal] = None
    # effective_date is after today (announced, not applied yet)
    is_upcoming: bool = False


class LiabilityRateChangePreviewResponse(BaseModel):
    """Effect of a rate change from its effective date on (nothing saved)."""
    effective_date: date
    previous_interest_rate: Decimal
    interest_rate: Decimal
    adjustment: str
    # outstanding principal on effective_date (payments before it applied)
    outstanding_principal: Decimal
    previous_emi: Optional[Decimal] = None
    new_emi: Optional[Decimal] = None
    # from effective_date on - at the old rate vs the new rate
    remaining_emis_before: Optional[int] = None
    remaining_emis_after: Optional[int] = None
    remaining_interest_before: Optional[Decimal] = None
    remaining_interest_after: Optional[Decimal] = None
    end_date_before: Optional[date] = None
    end_date_after: Optional[date] = None


# --------------------------------------------
# Bank statement import - EMI debits already recorded
# --------------------------------------------

class EmiImportRow(BaseModel):
    txn_date: date
    # signed, as imported (negative = debit)
    amount: Decimal
    description: Optional[str] = None


class EmiImportMatchRequest(BaseModel):
    account_id: int
    rows: list[EmiImportRow]


class EmiImportMatch(BaseModel):
    # position of the row in the request
    index: int
    # the transaction the EMI is already recorded with
    transaction_id: int
    txn_date: date
    amount: Decimal
    liability_id: UUID
    liability_name: str
    # posted by the EMI auto-pay (else linked to a payment by hand)
    is_auto_paid: bool = False


class EmiImportMatchResponse(BaseModel):
    matches: list[EmiImportMatch] = []
