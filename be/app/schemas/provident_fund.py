import re
from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.constants.provident_fund import (
    MAX_FINANCIAL_YEAR,
    MAX_PROJECTION_YEARS,
    MIN_FINANCIAL_YEAR,
    ContributionFrequency,
    EntryType,
    ProvidentFundStatus,
    SchemeType,
)
from app.utils.provident_fund_calculator import money

UAN_PATTERN = re.compile(r"^[0-9]{12}$")

# PPF rates are notified per quarter
PPF_RATE_MONTHS = (1, 4, 7, 10)


def strip_optional_text(value):
    if value is None:
        return value
    value = value.strip()
    return value or None


def round_money(value):
    return None if value is None else money(value)


def validate_scheme_type(value):
    if value not in SchemeType.ALL:
        raise ValueError(f"scheme_type must be one of {SchemeType.ALL}")
    return value


# --------------------------------------------
# Warnings (never block a save)
# --------------------------------------------

class ProvidentFundWarning(BaseModel):
    # PPF_LIMIT_EXCEEDED / PPF_MINIMUM_NOT_MET / PPF_DEPOSIT_AFTER_MATURITY /
    # NEGATIVE_BALANCE
    code: str
    message: str
    financial_year: Optional[int] = None
    entry_date: Optional[date] = None
    amount: Optional[Decimal] = None


# --------------------------------------------
# Account - Base / Create / Update
# --------------------------------------------

class ProvidentFundBase(BaseModel):
    investment_account_id: UUID
    scheme_type: str
    name: str = Field(..., min_length=1, max_length=150)
    # EPF: member id; PPF: account number
    account_number: Optional[str] = Field(None, max_length=100)
    # EPF only - 12 digits
    uan: Optional[str] = None
    # EPF: employer; PPF: bank / post office
    institution_name: Optional[str] = Field(None, max_length=150)
    branch: Optional[str] = Field(None, max_length=150)
    # EPF: date of joining; PPF: opening date
    opening_date: date
    # PPF only
    extension_blocks: int = Field(0, ge=0, le=10)
    extension_with_contribution: bool = True
    nominee: Optional[str] = Field(None, max_length=150)
    remarks: Optional[str] = None

    @field_validator("name", "account_number", "uan", "institution_name", "branch", "nominee", "remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @field_validator("name")
    @classmethod
    def name_required(cls, value):
        if not value:
            raise ValueError("Name is required")
        return value

    @field_validator("scheme_type")
    @classmethod
    def validate_scheme(cls, value):
        return validate_scheme_type(value)

    @field_validator("uan")
    @classmethod
    def validate_uan(cls, value):
        if value is not None and not UAN_PATTERN.match(value):
            raise ValueError("UAN must be 12 digits")
        return value

    @model_validator(mode="after")
    def validate_scheme_fields(self):
        if self.scheme_type != SchemeType.EPF and self.uan:
            raise ValueError("UAN is for EPF accounts only")
        if self.scheme_type != SchemeType.PPF and self.extension_blocks:
            raise ValueError("Extensions are for PPF accounts only")
        return self


class ProvidentFundCreate(ProvidentFundBase):
    pass


class ProvidentFundUpdate(ProvidentFundBase):
    pass


class ProvidentFundStatusUpdate(BaseModel):
    # ACTIVE / INACTIVE / CLOSED
    status: str
    # CLOSED: default today
    closed_date: Optional[date] = None
    # CLOSED: amount received - default the value on the closing date
    closed_amount: Optional[Decimal] = Field(None, ge=0)
    remarks: Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value):
        if value not in ProvidentFundStatus.ALL:
            raise ValueError(f"status must be one of {ProvidentFundStatus.ALL}")
        return value

    @field_validator("closed_amount")
    @classmethod
    def round_amount(cls, value):
        return round_money(value)


# --------------------------------------------
# Account - Response
# --------------------------------------------

class ProvidentFundResponse(BaseModel):
    # Stored
    id: UUID
    investment_account_id: UUID
    scheme_type: str
    name: str
    account_number: Optional[str] = None
    uan: Optional[str] = None
    institution_name: Optional[str] = None
    branch: Optional[str] = None
    opening_date: date
    extension_blocks: int
    extension_with_contribution: bool
    nominee: Optional[str] = None
    status: str
    closed_date: Optional[date] = None
    closed_amount: Optional[Decimal] = None
    remarks: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    # Joined from the investment account
    account_name: str
    account_type: Optional[str] = None
    provider_name: Optional[str] = None
    # Derived (as of today / the closing date) - never stored
    # balance with the interest credited so far (calculated interest of
    # past years included)
    balance: Decimal
    # interest of the current financial year, not credited yet
    accrued_interest: Decimal
    # balance + accrued interest (what counts in the net worth)
    current_value: Decimal
    opening_balance: Decimal
    total_contributions: Decimal
    total_withdrawals: Decimal
    total_transfers_in: Decimal
    total_transfers_out: Decimal
    # credited (as per the INTEREST entries or calculated)
    total_interest: Decimal
    # credited + accrued
    interest_earned: Decimal
    # current value - interest earned
    invested_amount: Decimal
    # EPF split of the contributions (of the entries with a split)
    employee_share: Decimal
    employer_share: Decimal
    vpf_share: Decimal
    # EPS - information only, not part of the balance
    pension_share: Decimal
    current_financial_year: int
    current_financial_year_label: str
    current_year_contributions: Decimal
    current_interest_rate: Decimal
    # EPF rate of the current year not declared yet - last known rate used
    rate_is_provisional: bool
    entries_count: int
    last_entry_date: Optional[date] = None
    last_contribution_date: Optional[date] = None
    # PPF only (empty for EPF)
    maturity_date: Optional[date] = None
    original_maturity_date: Optional[date] = None
    days_to_maturity: Optional[int] = None
    is_matured: Optional[bool] = None
    is_maturing_soon: Optional[bool] = None
    deposits_allowed: Optional[bool] = None
    year_deposit_limit: Optional[Decimal] = None
    # limit - deposits of the current year (0 when above the limit)
    year_deposit_remaining: Optional[Decimal] = None
    year_minimum_met: Optional[bool] = None
    warnings: list[ProvidentFundWarning] = []


class ProvidentFundSummaryResponse(BaseModel):
    total_count: int = 0
    active_count: int = 0
    inactive_count: int = 0
    closed_count: int = 0
    # open accounts (active + inactive) per scheme
    epf_count: int = 0
    ppf_count: int = 0
    # of the open accounts
    total_balance: Decimal = Decimal("0")
    total_accrued_interest: Decimal = Decimal("0")
    total_current_value: Decimal = Decimal("0")
    epf_value: Decimal = Decimal("0")
    ppf_value: Decimal = Decimal("0")
    total_contributions: Decimal = Decimal("0")
    total_interest_earned: Decimal = Decimal("0")
    total_invested: Decimal = Decimal("0")
    # EPS - information only
    total_pension_share: Decimal = Decimal("0")
    current_financial_year: int
    current_financial_year_label: str
    current_year_contributions: Decimal = Decimal("0")
    # the PPF limit is per person - all PPF accounts together
    ppf_current_year_deposits: Decimal = Decimal("0")
    ppf_year_deposit_remaining: Decimal = Decimal("0")
    ppf_maturing_soon_count: int = 0
    warnings_count: int = 0


# --------------------------------------------
# Entries
# --------------------------------------------

class ProvidentFundEntryBase(BaseModel):
    entry_date: date
    # OPENING_BALANCE / CONTRIBUTION / INTEREST / WITHDRAWAL /
    # TRANSFER_IN / TRANSFER_OUT
    entry_type: str = EntryType.CONTRIBUTION
    # Empty = sum of the EPF shares
    amount: Optional[Decimal] = Field(None, gt=0)
    # EPF only - optional split, adding up to amount
    employee_share: Optional[Decimal] = Field(None, ge=0)
    employer_share: Optional[Decimal] = Field(None, ge=0)
    vpf_share: Optional[Decimal] = Field(None, ge=0)
    # EPF only - EPS, information only (not part of amount)
    pension_share: Optional[Decimal] = Field(None, ge=0)
    # EPF contributions only - any day of the month, stored as the 1st
    wage_month: Optional[date] = None
    # INTEREST only (required): financial year by its starting year
    interest_fy: Optional[int] = Field(None, ge=MIN_FINANCIAL_YEAR, le=MAX_FINANCIAL_YEAR)
    # Optional bank transaction (PPF deposit / withdrawal)
    transaction_id: Optional[int] = None
    remarks: Optional[str] = None

    @field_validator("remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @field_validator("entry_type")
    @classmethod
    def validate_type(cls, value):
        if value not in EntryType.ALL:
            raise ValueError(f"entry_type must be one of {EntryType.ALL}")
        return value

    @field_validator("amount", "employee_share", "employer_share", "vpf_share", "pension_share")
    @classmethod
    def round_amounts(cls, value):
        return round_money(value)

    @field_validator("wage_month")
    @classmethod
    def first_of_month(cls, value):
        return value.replace(day=1) if value else value

    @model_validator(mode="after")
    def validate_entry(self):
        shares = [self.employee_share, self.employer_share, self.vpf_share]
        has_split = any(x is not None for x in shares)

        if self.amount is None:
            if not has_split:
                raise ValueError("Amount is required")
            self.amount = money(sum((x or Decimal("0") for x in shares), Decimal("0")))
            if self.amount <= 0:
                raise ValueError("Amount must be greater than zero")
        elif has_split and sum((x or Decimal("0") for x in shares), Decimal("0")) != self.amount:
            raise ValueError("Employee, employer and VPF shares must add up to the amount")

        if self.wage_month is not None and self.entry_type != EntryType.CONTRIBUTION:
            raise ValueError("Wage month is for contributions only")

        if self.entry_type == EntryType.INTEREST and self.interest_fy is None:
            raise ValueError("interest_fy (financial year of the interest) is required for interest")
        if self.entry_type != EntryType.INTEREST and self.interest_fy is not None:
            raise ValueError("interest_fy is for interest entries only")
        return self


class ProvidentFundEntryCreate(ProvidentFundEntryBase):
    pass


class ProvidentFundEntryUpdate(ProvidentFundEntryBase):
    pass


class ProvidentFundInterestUpdate(BaseModel):
    """Credited / edited interest of one financial year (replaces the calculated one)."""
    amount: Decimal = Field(..., gt=0)
    # Default: 31 March of the year (today while the year is running)
    entry_date: Optional[date] = None
    employee_share: Optional[Decimal] = Field(None, ge=0)
    employer_share: Optional[Decimal] = Field(None, ge=0)
    remarks: Optional[str] = None

    @field_validator("amount", "employee_share", "employer_share")
    @classmethod
    def round_amounts(cls, value):
        return round_money(value)

    @field_validator("remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_split(self):
        shares = [self.employee_share, self.employer_share]
        if any(x is not None for x in shares) and sum((x or Decimal("0") for x in shares), Decimal("0")) != self.amount:
            raise ValueError("Employee and employer shares must add up to the amount")
        return self


class ProvidentFundEntryResponse(BaseModel):
    id: UUID
    provident_fund_id: UUID
    entry_date: date
    entry_type: str
    amount: Decimal
    employee_share: Optional[Decimal] = None
    employer_share: Optional[Decimal] = None
    vpf_share: Optional[Decimal] = None
    pension_share: Optional[Decimal] = None
    wage_month: Optional[date] = None
    interest_fy: Optional[int] = None
    interest_fy_label: Optional[str] = None
    transaction_id: Optional[int] = None
    remarks: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    # Derived
    financial_year: int
    financial_year_label: str
    # balance after this entry (interest of past years included)
    balance_after: Optional[Decimal] = None
    # Linked bank transaction
    transaction_date: Optional[date] = None
    transaction_description: Optional[str] = None
    transaction_amount: Optional[Decimal] = None
    account_name: Optional[str] = None
    # Warnings of the account about the year / date of this entry
    warnings: list[ProvidentFundWarning] = []


# --------------------------------------------
# Statement (year-wise passbook)
# --------------------------------------------

class ProvidentFundMonth(BaseModel):
    month: date
    label: str
    # balance interest is paid on (PPF: lowest from the 5th; EPF: start of
    # the month less withdrawals)
    eligible_balance: Decimal
    interest_rate: Decimal
    interest: Decimal
    closing_balance: Decimal
    # month over (its interest is part of the accrued interest)
    is_complete: bool


class ProvidentFundYear(BaseModel):
    financial_year: int
    label: str
    start_date: date
    end_date: date
    is_current: bool
    opening_balance: Decimal
    # OPENING_BALANCE entry of the year
    opening_balance_entry: Decimal
    contributions: Decimal
    employee_share: Decimal
    employer_share: Decimal
    vpf_share: Decimal
    pension_share: Decimal
    transfers_in: Decimal
    transfers_out: Decimal
    withdrawals: Decimal
    # ACTUAL: as entered; CALCULATED: past year without an entry;
    # ACCRUED: current year so far
    interest: Decimal
    interest_source: str
    interest_entry_id: Optional[UUID] = None
    calculated_interest: Decimal
    projected_interest: Decimal
    interest_rate: Decimal
    rate_is_provisional: bool
    closing_balance: Decimal
    # PPF only
    deposit_limit_exceeded: Optional[bool] = None
    minimum_met: Optional[bool] = None
    months: list[ProvidentFundMonth] = []


class ProvidentFundStatementResponse(BaseModel):
    provident_fund: ProvidentFundResponse
    # oldest first
    years: list[ProvidentFundYear] = []


# --------------------------------------------
# Interest rates
# --------------------------------------------

class ProvidentFundRateBase(BaseModel):
    scheme_type: str
    # EPF: 1 April; PPF: first day of a quarter
    effective_from: date
    interest_rate: Decimal = Field(..., ge=0, le=100)
    remarks: Optional[str] = None

    @field_validator("scheme_type")
    @classmethod
    def validate_scheme(cls, value):
        return validate_scheme_type(value)

    @field_validator("remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @field_validator("interest_rate")
    @classmethod
    def round_rate(cls, value):
        return value.quantize(Decimal("0.001"))

    @model_validator(mode="after")
    def validate_period(self):
        if self.effective_from.day != 1:
            raise ValueError("effective_from must be the first day of a month")
        if self.scheme_type == SchemeType.EPF and self.effective_from.month != 4:
            raise ValueError("EPF rates are declared per financial year - effective_from must be 1 April")
        if self.scheme_type == SchemeType.PPF and self.effective_from.month not in PPF_RATE_MONTHS:
            raise ValueError("PPF rates are notified per quarter - effective_from must be 1 Jan / Apr / Jul / Oct")
        return self


class ProvidentFundRateCreate(ProvidentFundRateBase):
    pass


class ProvidentFundRateUpdate(ProvidentFundRateBase):
    pass


class ProvidentFundRateResponse(BaseModel):
    id: UUID
    scheme_type: str
    effective_from: date
    interest_rate: Decimal
    remarks: Optional[str] = None
    # OFFICIAL / USER
    source: str
    # USER rate hiding an official rate of the same date
    official_rate: Optional[Decimal] = None
    # own rates only
    is_editable: bool


# --------------------------------------------
# Calculator (projection, nothing saved)
# --------------------------------------------

class ProvidentFundCalculateRequest(BaseModel):
    scheme_type: str
    # Default: the current financial year
    start_financial_year: Optional[int] = Field(None, ge=MIN_FINANCIAL_YEAR, le=MAX_FINANCIAL_YEAR)
    # PPF: 15 (the tenure)
    years: int = Field(15, ge=1, le=MAX_PROJECTION_YEARS)
    # Default: the rate in force today (official / own)
    interest_rate: Optional[Decimal] = Field(None, ge=0, le=100)
    contribution_amount: Decimal = Field(Decimal("0"), ge=0)
    # Default: PPF YEARLY, EPF MONTHLY
    contribution_frequency: Optional[str] = None
    opening_balance: Decimal = Field(Decimal("0"), ge=0)
    # Contribution raised every year by this % (EPF salary hikes)
    annual_increase_percentage: Decimal = Field(Decimal("0"), ge=0, le=100)

    @field_validator("scheme_type")
    @classmethod
    def validate_scheme(cls, value):
        return validate_scheme_type(value)

    @model_validator(mode="after")
    def default_frequency(self):
        if self.contribution_frequency is None:
            self.contribution_frequency = (
                ContributionFrequency.YEARLY
                if self.scheme_type == SchemeType.PPF
                else ContributionFrequency.MONTHLY
            )
        if self.contribution_frequency not in ContributionFrequency.ALL:
            raise ValueError(f"contribution_frequency must be one of {ContributionFrequency.ALL}")
        return self


class ProvidentFundProjectionYear(BaseModel):
    financial_year: int
    label: str
    opening_balance: Decimal
    contributions: Decimal
    interest: Decimal
    closing_balance: Decimal


class ProvidentFundCalculateResponse(BaseModel):
    scheme_type: str
    interest_rate: Decimal
    contribution_frequency: str
    start_date: date
    end_date: date
    opening_balance: Decimal
    total_contributions: Decimal
    total_interest: Decimal
    maturity_amount: Decimal
    years: list[ProvidentFundProjectionYear] = []
    warnings: list[ProvidentFundWarning] = []
