from pydantic import BaseModel
from typing import Optional
from uuid import UUID
from datetime import datetime

class InvestmentAccountBase(BaseModel):
    name: str
    account_type: str
    provider_name: Optional[str] = None
    account_number: Optional[str] = None
    notes: Optional[str] = None

class InvestmentAccountCreate(InvestmentAccountBase):
    pass

class InvestmentAccountUpdate(InvestmentAccountBase):
    pass

class InvestmentAccountResponse(InvestmentAccountBase):
    id: UUID
    user_id: int
    created_at: datetime
    updated_at: datetime
    class Config:
        from_attributes = True