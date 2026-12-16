from pydantic import BaseModel, model_validator
from typing import Any, List, Optional
from datetime import date
from uuid import UUID

# -------- TRANSACTIONS --------

class TransactionBase(BaseModel):
    txn_date: date
    description: str
    amount: float
    type_id: Optional[int] = None
    category_id: Optional[int]  = None
    subcategory_id: Optional[int] = None
    account_id: Optional[int] = None


class TransactionSplitItem(BaseModel):
    """
    One part of a split transaction.

    The amount carries the same sign as the parent transaction
    (negative = expense, positive = income) and all parts must
    add up to the parent amount.
    """
    amount: float
    category_id: int
    subcategory_id: Optional[int] = None
    description: Optional[str] = None


class TransactionSplitMixin(BaseModel):
    # Optional: split the amount across multiple categories / sub categories.
    # When provided the top-level category_id / subcategory_id are ignored
    # and one transaction row is created per split item.
    splits: Optional[List[TransactionSplitItem]] = None

    @model_validator(mode="after")
    def validate_splits(self):
        if self.splits is not None:
            # imported lazily to avoid a circular import (service -> schemas)
            from app.services.transaction_split_service import (
                TransactionSplitService,
            )
            self.splits = TransactionSplitService.validate_splits(
                self.amount,
                self.splits,
            )
        return self


class TransactionCreate(TransactionBase, TransactionSplitMixin):
    pass

class TransactionUpdate(TransactionBase, TransactionSplitMixin):
    # With `splits` the saved transaction is converted into split parts:
    # the existing row becomes the first part, the others are new rows.
    pass


class TransactionSplitRequest(BaseModel):
    """Body of POST /transactions/{id}/split - splits an already saved transaction."""
    splits: List[TransactionSplitItem]


class TransactionMergeRequest(BaseModel):
    """
    Body of POST /transactions/split-group/{group_id}/merge - joins the parts
    back into one transaction. Category defaults to the first part's.
    """
    category_id: Optional[int] = None
    subcategory_id: Optional[int] = None

class TransactionResponse(TransactionBase):
    id: int
    type_name: Optional[str] = None
    category_name: Optional[str] = None
    subcategory_name: Optional[str] = None
    account_name: Optional[str] = None
    split_group_id: Optional[str] = None
    split_count: Optional[int] = None
    split_total: Optional[float] = None
    # set when posted automatically from a recurring transaction
    recurring_transaction_id: Optional[UUID] = None
    recurring_occurrence_date: Optional[date] = None
    recurring_transaction_name: Optional[str] = None

    class Config:
        orm_mode = True


# -------- MASTER DATA --------

class Category(BaseModel):
    id: int
    name: str
    include_in_reports: bool = True
    class Config:
        orm_mode = True


class SubCategory(BaseModel):
    id: int
    name: str
    category_id: int

    class Config:
        orm_mode = True


class Account(BaseModel):
    id: int
    name: str
    opening_balance: float = 0
    current_balance: float = 0

    class Config:
        orm_mode = True


class Type(BaseModel):
    id: int
    name: str

    class Config:
        orm_mode = True

class UserCreate(BaseModel):
    email: str
    password: str


class UserLogin(BaseModel):
    email: str
    password: str

class BulkUpdateRequest(BaseModel):
    ids: List[int]

    type_id: Optional[int] = None
    category_id: Optional[int] = None
    subcategory_id: Optional[int] = None
    account_id: Optional[int] = None

class TypeDto(BaseModel):
    id: int
    name: str
    is_system: bool

class TypeCreate(BaseModel):
    name: str

class CategoryDto(BaseModel):
    id: int
    name: str
    type_id: int
    type_name: str
    include_in_reports: bool = True

    class Config:
        from_attributes = True

class CategoryCreate(BaseModel):
    name: str
    type_id: int
    include_in_reports: bool = True

class SubCategoryDto(BaseModel):
    id: int
    name: str
    category_id: int
    category_name: str
    keywords: str | None = None

class SubCategoryCreate(BaseModel):
    name: str
    category_id: int
    keywords: str | None = None

class AccountCreate(BaseModel):
    name: str
    opening_balance: float = 0
    current_balance: float = 0

class RegisterRequest(BaseModel):
    first_name: str
    last_name: str | None = None
    mobile: str | None = None

    email: str
    password: str

class RefreshRequest(
    BaseModel
):
    refresh_token: str

class ApiResponse(BaseModel):
    success: bool
    message: str
    data: Any