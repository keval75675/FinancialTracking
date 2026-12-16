from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.constants.fixed_deposit import (
    CompoundingFrequency,
    FixedDepositStatus,
    InterestPayout,
)


# --------------------------------------------
# Base / Create / Update
# --------------------------------------------

class FixedDepositBase(BaseModel):
    investment_account_id: UUID
    name: str = Field(..., min_length=1, max_length=150)
    bank_name: Optional[str] = None
    branch: Optional[str] = None
    fd_number: Optional[str] = None
    principal_amount: Decimal = Field(..., gt=0)
    interest_rate: Decimal = Field(..., gt=0, le=100)
    tenure_months: int = Field(0, ge=0)
    tenure_days: int = Field(0, ge=0)
    compounding_frequency: str = CompoundingFrequency.QUARTERLY
    interest_payout: str = InterestPayout.CUMULATIVE
    start_date: date
    auto_renew: bool = False
    nominee: Optional[str] = None
    remarks: Optional[str] = None

    @field_validator("name", "bank_name", "branch", "fd_number", "nominee")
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

    @field_validator("compounding_frequency")
    @classmethod
    def validate_compounding(cls, value):
        if value not in CompoundingFrequency.ALL:
            raise ValueError(
                f"compounding_frequency must be one of {CompoundingFrequency.ALL}"
            )
        return value

    @field_validator("interest_payout")
    @classmethod
    def validate_payout(cls, value):
        if value not in InterestPayout.ALL:
            raise ValueError(
                f"interest_payout must be one of {InterestPayout.ALL}"
            )
        return value

    @model_validator(mode="after")
    def validate_tenure(self):
        if (self.tenure_months or 0) == 0 and (self.tenure_days or 0) == 0:
            raise ValueError("Tenure must be greater than zero")
        return self


class FixedDepositCreate(FixedDepositBase):
    pass


class FixedDepositUpdate(FixedDepositBase):
    pass


# --------------------------------------------
# Status change (mature / close / renew)
# --------------------------------------------

class FixedDepositStatusUpdate(BaseModel):
    status: str
    closed_date: Optional[date] = None
    closed_amount: Optional[Decimal] = Field(None, ge=0)
    remarks: Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value):
        if value not in FixedDepositStatus.ALL:
            raise ValueError(
                f"status must be one of {FixedDepositStatus.ALL}"
            )
        return value


# --------------------------------------------
# Response
# --------------------------------------------

class FixedDepositResponse(BaseModel):
    # Stored
    id: UUID
    investment_account_id: UUID
    name: str
    bank_name: Optional[str] = None
    branch: Optional[str] = None
    fd_number: Optional[str] = None
    principal_amount: Decimal
    interest_rate: Decimal
    tenure_months: int
    tenure_days: int
    compounding_frequency: str
    interest_payout: str
    start_date: date
    auto_renew: bool
    nominee: Optional[str] = None
    status: str
    closed_date: Optional[date] = None
    closed_amount: Optional[Decimal] = None
    remarks: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    # Joined from investment account
    account_name: str
    account_type: Optional[str] = None
    provider_name: Optional[str] = None
    # Derived (calculated on read, never stored)
    maturity_date: date
    maturity_amount: Decimal
    total_interest: Decimal
    periodic_payout: Decimal
    current_value: Decimal
    total_days: int
    days_elapsed: int
    days_remaining: int
    progress_percentage: Decimal
    is_overdue: bool
    is_maturing_soon: bool


class FixedDepositSummaryResponse(BaseModel):
    total_deposits: int = 0
    active_count: int = 0
    matured_count: int = 0
    closed_count: int = 0
    renewed_count: int = 0
    maturing_soon_count: int = 0
    overdue_count: int = 0
    total_principal: Decimal = Decimal("0")
    total_maturity_amount: Decimal = Decimal("0")
    total_interest: Decimal = Decimal("0")
    total_current_value: Decimal = Decimal("0")
    average_interest_rate: Decimal = Decimal("0")


# --------------------------------------------
# Calculator (preview without saving)
# --------------------------------------------

class FixedDepositCalculateRequest(BaseModel):
    principal_amount: Decimal = Field(..., gt=0)
    interest_rate: Decimal = Field(..., gt=0, le=100)
    tenure_months: int = Field(0, ge=0)
    tenure_days: int = Field(0, ge=0)
    compounding_frequency: str = CompoundingFrequency.QUARTERLY
    interest_payout: str = InterestPayout.CUMULATIVE
    start_date: date

    @model_validator(mode="after")
    def validate_tenure(self):
        if (self.tenure_months or 0) == 0 and (self.tenure_days or 0) == 0:
            raise ValueError("Tenure must be greater than zero")
        return self


class FixedDepositCalculateResponse(BaseModel):
    maturity_date: date
    maturity_amount: Decimal
    total_interest: Decimal
    periodic_payout: Decimal
    total_days: int
