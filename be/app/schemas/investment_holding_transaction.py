from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.constants.investment_transaction_type import InvestmentTransactionType
from app.schemas.investment_holding import InvestmentHoldingListResponse, strip_optional_text
from app.utils.holding_payment_calculator import money, payment_amount

UNIT_PAYMENTS = [InvestmentTransactionType.BUY, InvestmentTransactionType.SELL]


# --------------------------------------------
# Payment of a holding - Base / Create / Update
# --------------------------------------------

class InvestmentHoldingTransactionBase(BaseModel):
    """
    A manual payment of a holding:
    - BUY / SELL (MARKET types - gold, NPS): units (grams) and price (rate
      per unit); amount = what was paid / received, default units x price
      (e.g. with making charges / GST it is more).
    - DEPOSIT / WITHDRAWAL (VALUE types - SSY, NSC ...): amount only.
    Which ones a holding takes: InvestmentTransactionType.PAYMENTS.
    """
    transaction_date: date
    transaction_type: str
    units: Optional[Decimal] = Field(None, gt=0)
    price: Optional[Decimal] = Field(None, gt=0)
    amount: Optional[Decimal] = Field(None, gt=0)
    reference_no: Optional[str] = Field(None, max_length=100)
    remarks: Optional[str] = None

    @field_validator("transaction_type")
    @classmethod
    def validate_type(cls, value):
        if value not in InvestmentTransactionType.ALL_PAYMENTS:
            raise ValueError(f"transaction_type must be one of {InvestmentTransactionType.ALL_PAYMENTS}")
        return value

    @field_validator("amount")
    @classmethod
    def round_amount(cls, value):
        return None if value is None else money(value)

    @field_validator("reference_no", "remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_payment(self):
        if self.transaction_type in UNIT_PAYMENTS:
            if self.units is None or self.price is None:
                raise ValueError("Units and price are required to buy / sell")
            self.amount = payment_amount(self.units, self.price, self.amount)
            if self.amount <= 0:
                raise ValueError("Amount must be greater than zero")
        else:
            if self.units is not None or self.price is not None:
                raise ValueError("Units and price are for buy / sell only - enter the amount")
            if self.amount is None:
                raise ValueError("Amount is required")
        return self


class InvestmentHoldingTransactionCreate(InvestmentHoldingTransactionBase):
    pass


class InvestmentHoldingTransactionUpdate(InvestmentHoldingTransactionBase):
    pass


# --------------------------------------------
# Payment - Response
# --------------------------------------------

class InvestmentHoldingTransactionResponse(BaseModel):
    id: UUID
    investment_holding_id: UUID
    investment_account_id: UUID
    investment_id: UUID
    transaction_date: date
    transaction_type: str
    units: Decimal
    price: Decimal
    amount: Decimal
    # invested amount added (BUY / DEPOSIT) or taken out at the average
    # cost (SELL / WITHDRAWAL)
    cost_amount: Decimal
    reference_no: Optional[str] = None
    remarks: Optional[str] = None
    import_source: Optional[str] = None
    user_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class InvestmentHoldingTransactionResult(InvestmentHoldingTransactionResponse):
    """Create / update: the payment and the holding after it."""
    holding: InvestmentHoldingListResponse


class InvestmentHoldingTransactionDeleteResponse(BaseModel):
    message: str
    # the holding without the payment
    holding: InvestmentHoldingListResponse
