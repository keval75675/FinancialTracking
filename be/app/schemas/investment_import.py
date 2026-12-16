from datetime import date
from decimal import Decimal
from typing import List, Optional
from numpy import number
from pydantic import BaseModel, Field
from decimal import Decimal
from pydantic import BaseModel

class ImportedInvestmentAccount(BaseModel):
    account_name: str
    account_type: str
    dp_id: str | None = None
    client_id: str |None = None
    folios: int = 0
    balance: Decimal = Decimal("0")
    statement_account_id: str

class ImportedInvestor(BaseModel):
    name: str
    pan: Optional[str] = None
    email: Optional[str] = None
    mobile: Optional[str] = None

class ImportedHolding(BaseModel):
    isin: Optional[str] = None
    folio_number: Optional[str] = None
    investment_type: str = Field(
        ...,
        description="MF / STOCK"
    )
    scheme_name: str
    amc_name: Optional[str] = None
    company_name: Optional[str] = None
    category: Optional[str] = None
    sector: Optional[str] = None
    exchange: Optional[str] = None
    units: Decimal = Decimal("0")
    nav: Decimal = Decimal("0")
    current_price: Decimal = Decimal("0")
    current_value: Decimal = Decimal("0")
    remarks: Optional[str] = None
    statement_account_id: str


# --------------------------------------------
# Investment Transaction
# --------------------------------------------

class ImportedTransaction(BaseModel):
    folio_number: Optional[str] = None
    isin: Optional[str] = None
    investment_type: str
    scheme_name: str
    transaction_date: date
    transaction_type: str
    amount: Decimal = Decimal("0")
    units: Decimal = Decimal("0")
    nav: Decimal = Decimal("0")
    balance_units: Optional[Decimal] = None
    remarks: Optional[str] = None


# --------------------------------------------
# Warning
# --------------------------------------------

class ImportWarning(BaseModel):
    type: str
    message: str


# --------------------------------------------
# Preview Response
# --------------------------------------------

class ImportAnalysis(BaseModel):
    existing_accounts: int = 0
    new_accounts: int = 0
    existing_investments: int = 0
    new_investments: int = 0
    existing_holdings: int = 0
    new_holdings: int = 0
    existing_transactions: int = 0
    new_transactions: int = 0
    warnings: int = 0

class InvestmentImportSummary(BaseModel):
    total_accounts: int = 0
    total_holdings: int = 0
    total_transactions: int = 0
    mutual_funds: int = 0
    stocks: int = 0
    portfolio_value: Decimal = Decimal("0")

class InvestmentImportPreview(BaseModel):
    source: str
    statement_number: Optional[str] = None
    statement_hash: Optional[str] = None
    generated_on: Optional[date] = None
    statement_from: Optional[date] = None
    statement_to: Optional[date] = None
    investor: ImportedInvestor
    holdings: List[ImportedHolding] = []
    transactions: List[ImportedTransaction] = []
    warnings: List[ImportWarning] = []
    total_holdings: int = 0
    total_transactions: int = 0
    total_portfolio_value: Decimal = Decimal("0")
    accounts: list[ImportedInvestmentAccount] = []
    analysis: ImportAnalysis
    summary: InvestmentImportSummary = Field(default_factory=InvestmentImportSummary)

