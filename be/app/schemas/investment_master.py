from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, computed_field, field_validator, model_validator

from app.constants.investment_type import InvestmentType


def strip_optional_text(value):
    if value is None:
        return value
    value = value.strip()
    return value or None


class InvestmentMasterBase(BaseModel):
    investment_type: str
    code: str
    name: str
    isin: Optional[str] = None
    amc_name: Optional[str] = None
    exchange: Optional[str] = None
    category: Optional[str] = None
    sector: Optional[str] = None
    currency: Optional[str] = "INR"
    is_active: bool = True


class InvestmentMasterInput(InvestmentMasterBase):
    """
    Create / update - the type must be one of the static types
    (app/constants/investment_type.py). Stored rows are read as they are.
    """
    code: str = Field(..., max_length=50)
    name: str = Field(..., max_length=250)
    isin: Optional[str] = Field(None, max_length=30)
    amc_name: Optional[str] = Field(None, max_length=150)
    exchange: Optional[str] = Field(None, max_length=20)
    category: Optional[str] = Field(None, max_length=100)
    sector: Optional[str] = Field(None, max_length=100)

    @field_validator("investment_type")
    @classmethod
    def validate_type(cls, value):
        if value not in InvestmentType.ALL:
            raise ValueError(f"investment_type must be one of {InvestmentType.ALL}")
        return value

    @field_validator("code", "name", "isin", "amc_name", "exchange", "category", "sector", "currency")
    @classmethod
    def strip_text(cls, value):
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_fields(self):
        if not self.code:
            raise ValueError("Code is required")
        if not self.name:
            raise ValueError("Name is required")
        if self.investment_type == InvestmentType.MF and not self.amc_name:
            raise ValueError("AMC name is required for mutual funds")
        if self.investment_type == InvestmentType.STOCK and not self.exchange:
            raise ValueError("Exchange is required for stocks")
        self.currency = self.currency or "INR"
        return self


class InvestmentMasterCreate(InvestmentMasterInput):
    pass

class InvestmentMasterUpdate(InvestmentMasterInput):
    pass

class InvestmentMasterResponse(InvestmentMasterBase):
    id: UUID
    user_id: Optional[int] = None

    # Market data (app/constants/market_data.py) - read only, kept up to
    # date by the market data jobs
    amfi_code: Optional[str] = None
    isin_reinvest: Optional[str] = None
    scheme_type: Optional[str] = None
    plan_type: Optional[str] = None
    option_type: Optional[str] = None
    nse_symbol: Optional[str] = None
    nse_series: Optional[str] = None
    bse_code: Optional[str] = None
    bse_group: Optional[str] = None
    # MANUAL / CAS / AMFI / NSE / BSE (stored rows always have one)
    data_source: Optional[str] = None
    # MF / STOCK: latest NAV / close
    last_price: Optional[Decimal] = None
    last_price_date: Optional[date] = None
    previous_close: Optional[Decimal] = None
    price_source: Optional[str] = None
    last_synced_at: Optional[datetime] = None
    missing_since: Optional[date] = None
    history_from: Optional[date] = None

    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def day_change(self) -> Optional[Decimal]:
        """Latest price - the close / NAV before it."""
        if self.last_price is None or not self.previous_close:
            return None
        return self.last_price - self.previous_close

    @computed_field
    @property
    def day_change_percentage(self) -> Optional[Decimal]:
        if self.day_change is None:
            return None
        return (self.day_change / self.previous_close * Decimal("100")).quantize(Decimal("0.01"))

    class Config:
        from_attributes = True

class InvestmentMasterPage(BaseModel):
    """GET /investments/search - filtered, sorted, one page."""
    items: list[InvestmentMasterResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class InvestmentLookupItem(BaseModel):
    """Search as you type (holding form) - what the picker shows."""
    id: UUID
    investment_type: str
    code: str
    name: str
    isin: Optional[str] = None
    amc_name: Optional[str] = None
    category: Optional[str] = None
    sector: Optional[str] = None
    exchange: Optional[str] = None
    nse_symbol: Optional[str] = None
    bse_code: Optional[str] = None
    plan_type: Optional[str] = None
    option_type: Optional[str] = None
    last_price: Optional[Decimal] = None
    last_price_date: Optional[date] = None
    user_id: Optional[int] = None

    class Config:
        from_attributes = True


class InvestmentFilterOptions(BaseModel):
    """Values the master list can be filtered on (from the stored masters)."""
    categories: list[str] = []
    amc_names: list[str] = []
    sectors: list[str] = []
    exchanges: list[str] = []
    data_sources: list[str] = []


class PricePoint(BaseModel):
    price_date: date
    close: Decimal
    open: Optional[Decimal] = None
    high: Optional[Decimal] = None
    low: Optional[Decimal] = None
    previous_close: Optional[Decimal] = None
    volume: Optional[int] = None
    source: str


class InvestmentPriceHistoryResponse(BaseModel):
    investment_id: UUID
    # NSE / BSE / NAV shown, and the markets with prices
    market: Optional[str] = None
    markets: list[str] = []
    interval: str
    from_date: date
    to_date: date
    prices: list[PricePoint] = []


class ManualPriceRequest(BaseModel):
    """Price of a fund / stock that is in no market data list."""
    price: Decimal = Field(..., gt=0, max_digits=18, decimal_places=6)
    price_date: date
