from datetime import date
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel



class InvestmentImportHistoryResponse(BaseModel):
    id: UUID
    source: str
    file_name: str | None = None
    statement_from: date | None = None
    statement_to: date | None = None
    investor_name: str | None = None
    accounts_found: int
    holdings_found: int
    transactions_found: int
    accounts_created: int
    investments_created: int
    holdings_created: int
    holdings_updated: int
    holdings_closed: int
    transactions_imported: int
    status: str
    error_message: str | None = None
    duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    class Config:
        from_attributes = True
