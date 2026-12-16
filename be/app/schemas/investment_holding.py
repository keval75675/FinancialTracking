from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator

from app.utils.holding_payment_calculator import money


def strip_optional_text(value):
    if value is None:
        return value
    value = value.strip()
    return value or None


class InvestmentHoldingBase(BaseModel):
    investment_account_id: UUID
    investment_id: UUID
    holding_type: str = "CURRENT"
    units: Decimal
    average_price: Decimal
    current_price: Decimal
    remarks: Optional[str] = None


class InvestmentHoldingInput(BaseModel):
    """
    Create / update. What is entered depends on the investment type
    (checked by InvestmentHoldingService):
    - MARKET types (GOLD / NPS): units, average_price and current_price
      (gold: grams, cost and rate per gram).
    - MF / STOCK: units and average_price - the price is the one of the
      investment master (market data); a current_price sent is not stored.
    - VALUE types (SSY / NSC / KVP / SCSS / PO_RD / LIC / OTHER):
      invested_amount and current_value as per the passbook - stored as
      units = 1, average_price = invested, current_price = value.
    """
    investment_account_id: UUID
    investment_id: UUID
    holding_type: str = "CURRENT"
    # MARKET types
    units: Optional[Decimal] = Field(None, ge=0)
    average_price: Optional[Decimal] = Field(None, ge=0)
    current_price: Optional[Decimal] = Field(None, ge=0)
    # VALUE types
    invested_amount: Optional[Decimal] = Field(None, ge=0)
    current_value: Optional[Decimal] = Field(None, ge=0)
    remarks: Optional[str] = Field(None, max_length=500)

    @field_validator("invested_amount", "current_value")
    @classmethod
    def round_amounts(cls, value):
        return None if value is None else money(value)

    @field_validator("remarks")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)


class InvestmentHoldingCreate(
    InvestmentHoldingInput
):
    pass


class InvestmentHoldingUpdate(
    InvestmentHoldingInput
):
    pass


class InvestmentHoldingResponse(
    InvestmentHoldingBase
):
    id: UUID
    invested_amount: Decimal
    current_value: Decimal
    profit_loss: Decimal
    profit_percentage: Decimal
    last_updated: Optional[datetime]
    # Price of the value: MF / STOCK - latest NAV / close of the
    # investment (app/utils/holding_valuation.py), others - as entered
    price_date: Optional[date] = None
    # AMFI / NSE / BSE ... (MF / STOCK)
    price_source: Optional[str] = None
    previous_close: Optional[Decimal] = None
    # units x (price - previous close)
    day_change: Optional[Decimal] = None
    day_change_percentage: Optional[Decimal] = None
    # MF / STOCK without a price yet are worth 0
    has_price: bool = True
    # price of the investment master (MF / STOCK) - none stored on the holding
    priced_by_market_data: bool = False
    created_at: datetime
    updated_at: datetime
    class Config:
        from_attributes = True

class InvestmentHoldingListResponse(
    InvestmentHoldingBase
):
    id: UUID
    investment_account_id: UUID
    investment_id: UUID
    units: Decimal
    average_price: Decimal
    current_price: Decimal
    invested_amount: Decimal
    current_value: Decimal
    profit_loss: Decimal
    profit_percentage: Decimal
    remarks: Optional[str]
    last_updated: Optional[datetime]
    # Price of the value: MF / STOCK - latest NAV / close of the
    # investment (app/utils/holding_valuation.py), others - as entered
    price_date: Optional[date] = None
    # AMFI / NSE / BSE ... (MF / STOCK)
    price_source: Optional[str] = None
    previous_close: Optional[Decimal] = None
    # units x (price - previous close)
    day_change: Optional[Decimal] = None
    day_change_percentage: Optional[Decimal] = None
    # MF / STOCK without a price yet are worth 0
    has_price: bool = True
    # price of the investment master (MF / STOCK) - none stored on the holding
    priced_by_market_data: bool = False
    created_at: datetime
    updated_at: datetime
    account_name: str
    investment_name: str
    investment_code: str
    investment_type: str
    category: Optional[str]
    sector: Optional[str]
    exchange: Optional[str]
    currency: Optional[str]
    # From the investment type (app/constants/investment_type.py)
    type_label: str
    # MARKET (units x price) / VALUE (amounts as entered)
    valuation_mode: str
    # MUTUAL_FUNDS / STOCKS / GOLD / SAVING_SCHEMES / OTHER_INVESTMENTS
    net_worth_component: str
    # payments (BUY / SELL or DEPOSIT / WITHDRAWAL) can be recorded
    allows_payments: bool
    # manual payments recorded
    payments_count: int = 0
    class Config:
        from_attributes = True