from datetime import date
from typing import Optional
from pydantic import BaseModel
from uuid import UUID

class AccountMappingRequest(BaseModel):
    statement_account_id: str
    statement_account_name: str
    statement_account_type: str
    mapped_account_id: Optional[UUID] = None
    create_new: bool = False
    new_account_name: Optional[str] = None


class HoldingImportRequest(BaseModel):
    statement_account_id: str
    isin: Optional[str] = None
    folio_number: Optional[str] = None
    account_name: Optional[str] = None
    investment_type: str
    scheme_name: str
    amc_name: Optional[str] = None
    company_name: Optional[str] = None
    category: Optional[str] = None
    sector: Optional[str] = None
    exchange: Optional[str] = None
    units: float
    nav: float
    current_price: float
    current_value: float
    symbol: str | None = None
    remarks: str | None = None
    amfi_code: str | None = None
    import_flag: bool = True


class TransactionImportRequest(BaseModel):

    # Statement account of the transaction - empty: the account of the
    # imported holding of the same investment
    statement_account_id: Optional[str] = None

    folio_number: Optional[str] = None

    isin: Optional[str] = None

    investment_type: str

    scheme_name: str

    transaction_date: str

    transaction_type: str

    amount: float

    units: float

    nav: float

    balance_units: Optional[float] = None

    remarks: Optional[str] = None

    import_flag: bool = True


class InvestmentImportRequest(BaseModel):
    source: str
    file_name: Optional[str] = None
    statement_hash: Optional[str] = None
    statement_from: Optional[date] = None
    statement_to: Optional[date] = None
    investor_name: Optional[str] = None
    account_mappings: list[AccountMappingRequest]
    holdings: list[HoldingImportRequest]
    transactions: list[TransactionImportRequest]

class InvestmentImportResponse(BaseModel):
    accounts_created: int
    investments_created: int
    transactions_imported: int
    holdings_created: int
    holdings_updated: int