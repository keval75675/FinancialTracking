import math

from app.services.categorizer import categorize_transaction, extract_merchant, prepare_subcategories
from fastapi import APIRouter, UploadFile, Depends, Query, Body, HTTPException
import pandas as pd
from sqlalchemy.orm import Session
from dateutil import parser
from pydantic import BaseModel
from typing import Optional
from uuid import UUID
from app.database import SessionLocal
from app.models.models import CategorizationLearning, Transaction,Type, Category, SubCategory,Account
from app.schemas.schemas import (
    TransactionCreate,
    TransactionUpdate,
    BulkUpdateRequest,
    TransactionSplitRequest,
    TransactionMergeRequest
)
from app.services.categorization import categorize
from app.dependencies import get_current_user
from datetime import date, datetime
from app.utils.column_mapper import normalize_columns
import hashlib
from io import BytesIO
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from app.services.update_account_balance import update_account_balance
from app.services.transaction_split_service import TransactionSplitService
from app.services.liability_auto_pay_service import EmiImportMatcher
from decimal import Decimal

def to_decimal(value):
    return Decimal(str(value))

def to_date(value):
    """Accepts a date or an ISO / free-form date string and returns a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return parser.parse(str(value)).date()

router = APIRouter()

class SaveTransactionsRequest(BaseModel):
    data: list

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.post("/upload")
async def upload(file: UploadFile,db: Session = Depends(get_db),user_id: int = Depends(get_current_user)):

    import pandas as pd

    filename = file.filename.lower()
    print(f"Processing file: {filename}")

    if filename.endswith(".xlsx"):
        df = pd.read_excel(file.file, engine="openpyxl")

    elif filename.endswith(".xls"):
        df = pd.read_excel(file.file, engine="xlrd")

    elif filename.endswith(".csv"):
        try:
            df = pd.read_csv(file.file, encoding="utf-8")
        except:
            file.file.seek(0)
            df = pd.read_csv(file.file, encoding="latin-1")

    else:
        raise Exception("Unsupported file type")

    df = df.fillna("")
    # ✅ STEP 2: Column Mapping
    date_col, desc_col, debit_col, credit_col = normalize_columns(df)

    if not desc_col:
        raise Exception(f"Description column not found. Columns: {df.columns}")

    # ✅ STEP 3: Clean amount
    import math

    def clean(val):
        if val is None:
            return 0

        val = str(val).strip()

        if val in ["", "-", "nan", "None"]:
            return 0

        try:
            num = float(val.replace(",", ""))
            if math.isnan(num) or math.isinf(num):
                return 0
            return num
        except:
            return 0
    def safe_value(val):
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return None
        return val

    result = []
    categories = db.query(Category).all()
    subcategories = db.query(SubCategory).all()
    prepared_subcategories = (prepare_subcategories(subcategories))
    learning_rules = db.query(CategorizationLearning).filter(CategorizationLearning.user_id== user_id).all()

    for _, row in df.iterrows():
        desc = safe_value(str(row.get(desc_col, "")))
        debit = clean(row.get(debit_col))
        credit = clean(row.get(credit_col))
        amount = credit if credit > 0 else -debit
        # type_id, cat_id, subcat_id = categorize(desc, amount, categories, subcategories)
        categorization = categorize_transaction(desc, amount, prepared_subcategories, learning_rules)
        result.append({
            "txn_date": safe_value(str(row[date_col])),
            "description": desc,
            "amount": safe_value(amount),
            "type_id": categorization["type_id"],
            "category_id": categorization["category_id"],
            "subcategory_id": categorization["subcategory_id"]
        })
    
    return result


@router.post("/save")
def save_transactions(request: SaveTransactionsRequest, user_id: int = Depends(get_current_user), db: Session = Depends(get_db)):
    saved = 0
    split_count = 0
    # 🔥 EMI: debits already recorded (EMI auto-pay / linked to a loan
    # payment) are not imported twice - unless the row says import_anyway
    emi_matcher = EmiImportMatcher(db, user_id)
    emi_matches = []

    for index, item in enumerate(request.data, start=1):
        hash_val = hashlib.sha256(
            f"{item['txn_date']}{item['description']}{item['amount']}".encode()
        ).hexdigest()
        txn_date = to_date(item["txn_date"])

        if not item.get("splits") and not item.get("import_anyway"):
            emi = emi_matcher.match(txn_date, item["amount"], item.get("account_id"))
            if emi:
                # remember the bank row the recorded EMI was matched with
                if not emi["transaction"].hash:
                    emi["transaction"].hash = hash_val
                emi_matches.append({
                    "row": index,
                    "transaction_id": emi["transaction_id"],
                    "liability_name": emi["liability_name"],
                    "txn_date": emi["txn_date"],
                })
                continue

        # 🔥 SPLIT: one row per part, all sharing a split_group_id.
        # The original hash is kept on every part so re-importing the
        # same bank row can still be detected.
        if item.get("splits"):
            try:
                splits = TransactionSplitService.validate_splits(
                    item["amount"],
                    TransactionSplitService.parse_splits(item["splits"]),
                )
            except ValueError as error:
                raise HTTPException(
                    status_code=400,
                    detail=f"Row {index}: {error}"
                )

            rows = TransactionSplitService.build_transactions(
                txn_date=txn_date,
                description=item["description"],
                type_id=item.get("type_id"),
                account_id=item["account_id"],
                user_id=user_id,
                splits=splits,
                hash_val=hash_val,
            )
            db.add_all(rows)
            update_account_balance(db, item["account_id"], item["amount"])
            saved += len(rows)
            split_count += 1
            continue

        txn = Transaction(
            txn_date=txn_date,
            description=item["description"],
            amount=item["amount"],
            type_id=item["type_id"],
            category_id=item["category_id"],
            subcategory_id=item["subcategory_id"],
            user_id=user_id,
            hash=hash_val,
            account_id= item["account_id"]
        )
        db.add(txn)
        update_account_balance(db,txn.account_id,txn.amount)
        saved += 1

    db.commit()
    return {
        "message": "Saved",
        "saved": saved,
        "split_transactions": split_count,
        "emi_matched": len(emi_matches),
        "emi_matches": emi_matches
    }


@router.get("")
def get_transactions(
    search: str = "",
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    type_id: Optional[int] = None,
    category_id: Optional[int] = None,
    subcategory_id: Optional[int] = None,
    account_id: Optional[int] = None,
    split_group_id: Optional[str] = None,
    recurring_transaction_id: Optional[UUID] = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "txn_date",
    sort_order: str = "desc",
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):

    query = db.query(Transaction)\
        .filter(
            Transaction.user_id == user_id
        )

    # 🔍 SEARCH
    if search:
        query = query.filter(
            Transaction.description.ilike(
                f"%{search}%"
            )
        )

    if start_date:
        query = query.filter(
            Transaction.txn_date >= start_date
        )

    if end_date:
        query = query.filter(
            Transaction.txn_date <= end_date
        )

    if type_id:
        query = query.filter(
            Transaction.type_id == type_id
        )
    
    if category_id:
        query = query.filter(
            Transaction.category_id == category_id
        )

    if subcategory_id:
        query = query.filter(
            Transaction.subcategory_id == subcategory_id
        )

    if account_id:
        query = query.filter(
            Transaction.account_id == account_id
        )

    # 🔥 all parts of one split transaction
    if split_group_id:
        query = query.filter(
            Transaction.split_group_id == split_group_id
        )

    # 🔥 RECURRING: transactions posted by one recurring transaction
    if recurring_transaction_id:
        query = query.filter(
            Transaction.recurring_transaction_id == recurring_transaction_id
        )

    allowed_columns = {
        "date": Transaction.txn_date,
        "amount": Transaction.amount,
        "description": Transaction.description
    }

    column = allowed_columns.get(
        sort_by,
        Transaction.txn_date
    )

    if sort_order == "asc":
        query = query.order_by(
            column.asc()
        )
    else:
        query = query.order_by(
            column.desc()
        )

    total_records = query.count()

    # 🔥 ORDER
    transactions = query.offset(
        (page - 1) * page_size
    ).limit(
        page_size
    ).all()

    # 🔥 SPLIT INFO (count / total per group on this page)
    split_groups = TransactionSplitService.get_group_summary(
        db,
        user_id,
        [txn.split_group_id for txn in transactions]
    )

    # 🔥 RESPONSE
    result = []

    for txn in transactions:
        split_info = split_groups.get(txn.split_group_id)

        result.append({
            "id": txn.id,
            "txn_date": txn.txn_date,
            "description": txn.description,
            "amount": txn.amount,
            "type_id": txn.type_id,
            "category_id": txn.category_id,
            "subcategory_id": txn.subcategory_id,
            "account_id": txn.account_id,
            "type_name":
                txn.type.name
                if txn.type else None,
            "category_name":
                txn.category.name
                if txn.category else None,
            "subcategory_name":
                txn.subcategory.name
                if txn.subcategory else None,
            "account_name":
                txn.account.name
                if txn.account else None,
            "split_group_id": txn.split_group_id,
            "split_count":
                split_info["count"]
                if split_info else None,
            "split_total":
                split_info["total"]
                if split_info else None,
            "recurring_transaction_id": txn.recurring_transaction_id,
            "recurring_occurrence_date": txn.recurring_occurrence_date,
            "recurring_transaction_name":
                txn.recurring_transaction.name
                if txn.recurring_transaction else None
        })

    return {
        "items": result,
        "total": total_records,
        "page": page,
        "page_size": page_size,
        "total_pages":
            math.ceil(
                total_records / page_size
            )
    }

@router.post("")
def create_transaction(
    data: TransactionCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):

    # 🔥 SPLIT: one row per category / sub category part
    if data.splits:
        rows = TransactionSplitService.build_transactions(
            txn_date=data.txn_date,
            description=data.description,
            type_id=data.type_id,
            account_id=data.account_id,
            user_id=user_id,
            splits=data.splits,
        )
        db.add_all(rows)
        update_account_balance(db, data.account_id, data.amount)
        db.commit()
        return {
            "message": "Transaction created",
            "split_group_id": rows[0].split_group_id,
            "split_count": len(rows)
        }

    txn = Transaction(
        txn_date=data.txn_date,
        description=data.description,
        amount=data.amount,
        type_id=data.type_id,
        category_id=data.category_id,
        subcategory_id=data.subcategory_id,
        account_id=data.account_id,
        user_id=user_id
    )

    db.add(txn)
    update_account_balance(db,txn.account_id,txn.amount)
    db.commit()
    return {
        "message": "Transaction created"
    }


@router.post("/bulk-delete")
def bulk_delete(
    ids: list[int] = Body(...),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):

    transactions = db.query(Transaction)\
        .filter(
            Transaction.user_id == user_id,
            Transaction.id.in_(ids)
        )\
        .all()

    group_ids = [txn.split_group_id for txn in transactions if txn.split_group_id]

    for txn in transactions:
        # keep the account balance in sync (same as single delete)
        if txn.account_id:
            update_account_balance(db, txn.account_id, -1 * txn.amount)
        db.delete(txn)

    # 🔥 SPLIT: a group left with a single part is no longer a split
    TransactionSplitService.cleanup_groups(db, user_id, group_ids)

    db.commit()

    return {
        "message": f"{len(transactions)} records deleted"
    }

@router.put("/bulk-update")
def bulk_update(
    request: BulkUpdateRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):

    transactions = db.query(Transaction)\
        .filter(
            Transaction.user_id == user_id,
            Transaction.id.in_(request.ids)
        )\
        .all()
    
    for txn in transactions:

        if request.type_id is not None:
            txn.type_id = request.type_id

        if request.category_id is not None:
            txn.category_id = request.category_id

        if request.subcategory_id is not None:
            txn.subcategory_id = request.subcategory_id

        if request.account_id is not None:
            txn.account_id = request.account_id

    db.commit()
    

    return {
        "message": f"{len(transactions)} records updated"
    }

@router.put("/{id}")
def update_transaction(
    id: int,
    data: TransactionUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):

    txn = db.query(Transaction)\
        .filter(
            Transaction.id == id,
            Transaction.user_id == user_id
        )\
        .first()

    if not txn:
        return {
            "message": "Transaction not found"
        }
    
    difference = txn.amount - to_decimal(data.amount)
    txn.txn_date = data.txn_date
    txn.description = data.description
    txn.amount = data.amount
    txn.type_id = data.type_id
    txn.category_id = data.category_id
    txn.subcategory_id = data.subcategory_id
    txn.account_id = data.account_id
    update_account_balance(db,txn.account_id,-(difference))

    # 🔥 SPLIT: convert the saved transaction into parts
    if data.splits:
        db.add_all(
            TransactionSplitService.split_existing(txn, data.splits)
        )
        db.commit()
        return {
            "message": "Transaction updated",
            "split_group_id": txn.split_group_id,
            "split_count": len(data.splits)
        }

    db.commit()
    
    return {
        "message": "Transaction updated"
    }

@router.post("/{id}/split")
def split_transaction(
    id: int,
    data: TransactionSplitRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    """
    Splits an already saved transaction across categories / sub categories.
    The row itself becomes the first part, the other parts are new rows
    sharing the same split_group_id. The account balance does not change.
    """
    txn = db.query(Transaction)\
        .filter(
            Transaction.id == id,
            Transaction.user_id == user_id
        )\
        .first()

    if not txn:
        raise HTTPException(
            status_code=404,
            detail="Transaction not found"
        )

    try:
        splits = TransactionSplitService.validate_splits(
            txn.amount,
            data.splits
        )
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    new_rows = TransactionSplitService.split_existing(txn, splits)
    db.add_all(new_rows)
    db.commit()

    return {
        "message": "Transaction split",
        "split_group_id": txn.split_group_id,
        "split_count": len(splits),
        "ids": [txn.id] + [row.id for row in new_rows]
    }

@router.post("/split-group/{split_group_id}/merge")
def merge_split_group(
    split_group_id: str,
    data: TransactionMergeRequest = Body(default=TransactionMergeRequest()),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    """
    Undo a split: joins all parts of the group back into one transaction.
    """
    txn = TransactionSplitService.merge_group(
        db,
        user_id,
        split_group_id,
        category_id=data.category_id,
        subcategory_id=data.subcategory_id
    )

    if not txn:
        raise HTTPException(
            status_code=404,
            detail="Split transaction not found"
        )

    db.commit()

    return {
        "message": "Transactions merged",
        "id": txn.id,
        "amount": txn.amount
    }

@router.delete("/{id}")
def delete_transaction(
    id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    txn = db.query(Transaction)\
        .filter(
            Transaction.id == id,
            Transaction.user_id == user_id
        )\
        .first()

    if not txn:
        return {
            "message": "Transaction not found"
        }

    split_group_id = txn.split_group_id

    db.delete(txn)
    update_account_balance(db,txn.account_id,-1 * txn.amount)

    # 🔥 SPLIT: deleting one part leaves the others untouched; a group
    # with a single remaining part is no longer a split
    remaining_parts = None
    if split_group_id:
        db.flush()
        remaining_parts = len(
            TransactionSplitService.get_group_parts(db, user_id, split_group_id)
        )
        TransactionSplitService.cleanup_groups(db, user_id, [split_group_id])

    db.commit()

    return {
        "message": "Transaction deleted",
        "split_group_id": split_group_id,
        "remaining_parts": remaining_parts
    }

@router.delete("/split-group/{split_group_id}")
def delete_split_group(
    split_group_id: str,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    """
    Deletes ALL parts of a split transaction (the whole original
    transaction) and reverses the full amount on the account balance.
    """
    parts = TransactionSplitService.get_group_parts(db, user_id, split_group_id)

    if not parts:
        raise HTTPException(
            status_code=404,
            detail="Split transaction not found"
        )

    total = sum(to_decimal(part.amount) for part in parts)

    for part in parts:
        if part.account_id:
            update_account_balance(db, part.account_id, -1 * part.amount)
        db.delete(part)

    db.commit()

    return {
        "message": f"Split transaction deleted ({len(parts)} parts)",
        "deleted": len(parts),
        "amount": total
    }

@router.get("/export")
def export_transactions(
    export_type: str = "filtered",  # page | filtered | selected
    ids: str = None,
    search: str = "",
    start_date: date = None,
    end_date: date = None,
    type_id: int = None,
    category_id: int = None,
    subcategory_id: int = None,
    account_id: int = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "txn_date",
    sort_order: str = "desc",
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    query = db.query(Transaction)\
    .filter(
        Transaction.user_id == user_id
    )

    if search:
        query = query.filter(
            Transaction.description.ilike(
                f"%{search}%"
            )
        )
    
    if start_date:
        query = query.filter(
            Transaction.txn_date >= start_date
        )

    if end_date:
        query = query.filter(
            Transaction.txn_date <= end_date
        )
    
    if category_id:
        query = query.filter(
            Transaction.category_id == category_id
        )
    
    if subcategory_id:
        query = query.filter(
            Transaction.subcategory_id == subcategory_id
        )
        
    if type_id:
        query = query.filter(
            Transaction.type_id == type_id
        )
    
    if account_id:
        query = query.filter(
            Transaction.account_id == account_id
        )
    allowed_columns = {
        "date": Transaction.txn_date,
        "amount": Transaction.amount,
        "description": Transaction.description
    }

    column = allowed_columns.get(
        sort_by,
        Transaction.txn_date
    )

    if sort_order == "asc":
        query = query.order_by(
            column.asc()
        )
    else:
        query = query.order_by(
            column.desc()
        )

    if export_type == "selected":
        selected_ids = [
            int(x)
            for x in ids.split(",")
        ]
        query = query.filter(
            Transaction.id.in_(selected_ids)
        )
    elif export_type == "page":
        query = query.offset(
            (page - 1) * page_size
        ).limit(page_size)
    else:
        pass

    records = query.all()
    wb = Workbook()
    ws = wb.active
    ws.title = "Transactions"

    ws.append([
        "Date",
        "Description",
        "Amount",
        "Type",
        "Category",
        "SubCategory",
        "Account"
    ])

    for txn in records:
        ws.append([
            txn.txn_date.strftime(
                "%d-%m-%Y"
            ),
            txn.description,
            float(txn.amount),
            txn.type.name
            if txn.type else "",
            txn.category.name
            if txn.category else "",
            txn.subcategory.name
            if txn.subcategory else "",
            txn.account.name
            if txn.account else ""
        ])
    
    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return StreamingResponse(
        stream,
        media_type= "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition":
            "attachment; filename=transactions.xlsx"
        }
    )

def save_learning_rule(
    db,
    user_id,
    description,
    category_id,
    subcategory_id
):

    merchant =extract_merchant(description)

    existing = db.query(CategorizationLearning).filter(
        CategorizationLearning.user_id == user_id,
        CategorizationLearning.merchant_name == merchant
    ).first()

    if existing:
        existing.category_id = category_id
        existing.subcategory_id = subcategory_id
        existing.usage_count += 1
    else:
        db.add(CategorizationLearning(
                user_id=user_id,
                merchant_name=merchant,
                category_id=category_id,
                subcategory_id=subcategory_id
            )
        )