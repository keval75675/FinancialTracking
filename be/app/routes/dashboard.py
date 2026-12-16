from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import extract, func, case
from datetime import datetime
from app.database import SessionLocal
from app.models.models import Transaction, Category, SubCategory
from app.dependencies import get_current_user

router = APIRouter()

# DB SESSION
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# MONTHLY REPORT
@router.get("/monthly-report")
def monthly_report(
    from_date: str,
    to_date: str,
    account_id: int = None,
    include_in_reports: bool = False,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):

    start_date = datetime.strptime(from_date, "%Y-%m-%d").date()
    end_date = datetime.strptime(to_date, "%Y-%m-%d").date()

    year_expr = extract("year", Transaction.txn_date)
    month_expr = extract("month", Transaction.txn_date)
    query = db.query(
        year_expr.label("year"),
        month_expr.label("month_number"),
        func.sum(
            case(
                (
                    Transaction.amount > 0,
                    Transaction.amount
                ),
                else_=0
            )
        ).label("income"),

        func.sum(
            case(
                (
                    Transaction.amount < 0,
                    Transaction.amount
                ),
                else_=0
            )
        ).label("expense")

    )\
    .filter(
        Transaction.user_id == user_id
    )\
    .filter(
        Transaction.txn_date >= start_date
    )\
    .filter(
        Transaction.txn_date <= end_date
    )

    if not include_in_reports:
        query = query.filter(
            Transaction.category.has(
                Category.include_in_reports == True
            )
        )

    if account_id:
        query = query.filter(
            Transaction.account_id == account_id
        )

    results = query\
        .group_by(year_expr, month_expr)\
        .order_by(year_expr, month_expr)\
        .all()

    final_result = []

    for row in results:
        year = int(row.year)
        month_number = int(row.month_number)
        income = float(row.income or 0)
        expense = abs(float(row.expense or 0))
        saving = income - expense
        final_result.append({
            "year": year,
            "month_number": month_number,
            "month": datetime(year, month_number, 1).strftime("%b %Y"),
            "income": income,
            "expense": expense,
            "saving": saving
        })

    return final_result
from sqlalchemy import func

@router.get("/category-report")
def category_report(
    from_date: str,
    to_date: str,
    account_id: int = None,
    include_in_reports: bool = False,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):

    start_date = datetime.strptime(from_date, "%Y-%m-%d").date()
    end_date = datetime.strptime(to_date, "%Y-%m-%d").date()

    query = db.query(
        Category.id.label("category_id"),
        Category.name.label("category"),
        func.sum(
            func.abs(Transaction.amount)
        ).label("amount")
    )\
    .join(
        Category,
        Transaction.category_id == Category.id
    )\
    .filter(
        Transaction.user_id == user_id
    )\
    .filter(
        Transaction.amount < 0
    )

    if not include_in_reports:
        query = query.filter(
            Transaction.category.has(
                Category.include_in_reports == True
            )
        )

    query = query.filter(
        Transaction.txn_date >= start_date
    ).filter(
        Transaction.txn_date <= end_date
    )

    if account_id:
        query = query.filter(
            Transaction.account_id == account_id
        )

    results = query\
        .group_by(
            Category.id,
            Category.name
        )\
        .order_by(
            func.sum(
                func.abs(Transaction.amount)
            ).desc()
        )\
        .all()

    final_result = []

    for row in results:
        final_result.append({
            "category_id": row.category_id,
            "category": row.category,
            "amount": float(row.amount)
        })

    return final_result

@router.get("/category-monthly-report")
def category_monthly_report(
    from_date: str,
    to_date: str,
    account_id: int = None,
    include_in_reports: bool = False,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    start_date = datetime.strptime(from_date, "%Y-%m-%d").date()
    end_date = datetime.strptime(to_date, "%Y-%m-%d").date()
    if start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="from_date must be before or equal to to_date"
        )

    year_expr = extract("year", Transaction.txn_date)
    month_expr = extract("month", Transaction.txn_date)
    query = db.query(
        year_expr.label("year"),
        month_expr.label("month_number"),
        Category.id.label("category_id"),
        Category.name.label("category"),
        func.sum(func.abs(Transaction.amount)).label("amount")
    ).join(
        Category,
        Transaction.category_id == Category.id
    ).filter(
        Transaction.user_id == user_id,
        Transaction.amount < 0,
        Transaction.txn_date >= start_date,
        Transaction.txn_date <= end_date
    )

    if not include_in_reports:
        query = query.filter(Category.include_in_reports == True)

    if account_id is not None:
        query = query.filter(Transaction.account_id == account_id)

    rows = query.group_by(
        year_expr,
        month_expr,
        Category.id,
        Category.name
    ).order_by(
        year_expr,
        month_expr,
        Category.name
    ).all()

    if not rows:
        return []

    categories = {
        row.category_id: row.category
        for row in rows
    }
    monthly_amounts = {
        (int(row.year), int(row.month_number), row.category_id): float(row.amount or 0)
        for row in rows
    }

    months = []
    year, month = start_date.year, start_date.month
    while (year, month) <= (end_date.year, end_date.month):
        months.append((year, month))
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1

    return [
        {
            "year": year,
            "month_number": month,
            "month_key": f"{year}-{month:02d}",
            "month": datetime(year, month, 1).strftime("%b %Y"),
            "category_id": category_id,
            "category": category,
            "amount": monthly_amounts.get((year, month, category_id), 0)
        }
        for year, month in months
        for category_id, category in categories.items()
    ]

@router.get("/subcategory-report")
def subcategory_report(
    category_id: int,
    from_date: str,
    to_date: str,
    account_id: int = None,
    include_in_reports: bool = False,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):

    start_date = datetime.strptime(from_date, "%Y-%m-%d").date()
    end_date = datetime.strptime(to_date, "%Y-%m-%d").date()

    query = db.query(
        SubCategory.name.label("subcategory"),
        func.sum(
            func.abs(Transaction.amount)
        ).label("amount")
    )\
    .join(
        SubCategory,
        Transaction.subcategory_id == SubCategory.id
    )\
    .filter(
        Transaction.user_id == user_id
    )\
    .filter(
        Transaction.category_id == category_id
    )\
    .filter(
        Transaction.amount < 0
    )

    if not include_in_reports:
        query = query.filter(
            Transaction.category.has( 
                Category.include_in_reports == True
            )
        )

    query = query.filter(
        Transaction.txn_date >= start_date
    ).filter(
        Transaction.txn_date <= end_date
    )

    if account_id:
        query = query.filter(
            Transaction.account_id == account_id
        )

    results = query\
        .group_by(SubCategory.name)\
        .order_by(
            func.sum(
                func.abs(Transaction.amount)
            ).desc()
        )\
        .all()

    final_result = []

    for row in results:
        final_result.append({
            "subcategory": row.subcategory,
            "amount": float(row.amount)
        })

    return final_result

@router.get("/subcategory-monthly-report")
def subcategory_monthly_report(
    category_id: int,
    from_date: str,
    to_date: str,
    account_id: int = None,
    include_in_reports: bool = False,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    start_date = datetime.strptime(from_date, "%Y-%m-%d").date()
    end_date = datetime.strptime(to_date, "%Y-%m-%d").date()
    if start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="from_date must be before or equal to to_date"
        )

    year_expr = extract("year", Transaction.txn_date)
    month_expr = extract("month", Transaction.txn_date)
    query = db.query(
        year_expr.label("year"),
        month_expr.label("month_number"),
        SubCategory.id.label("subcategory_id"),
        SubCategory.name.label("subcategory"),
        func.sum(func.abs(Transaction.amount)).label("amount")
    ).join(
        SubCategory,
        Transaction.subcategory_id == SubCategory.id
    ).filter(
        Transaction.user_id == user_id,
        Transaction.category_id == category_id,
        Transaction.amount < 0,
        Transaction.txn_date >= start_date,
        Transaction.txn_date <= end_date
    )

    if not include_in_reports:
        query = query.filter(
            Transaction.category.has(
                Category.include_in_reports == True
            )
        )

    if account_id is not None:
        query = query.filter(Transaction.account_id == account_id)

    rows = query.group_by(
        year_expr,
        month_expr,
        SubCategory.id,
        SubCategory.name
    ).order_by(
        year_expr,
        month_expr,
        SubCategory.name
    ).all()

    if not rows:
        return []

    subcategories = {
        row.subcategory_id: row.subcategory
        for row in rows
    }
    monthly_amounts = {
        (int(row.year), int(row.month_number), row.subcategory_id): float(row.amount or 0)
        for row in rows
    }

    months = []
    year, month = start_date.year, start_date.month
    while (year, month) <= (end_date.year, end_date.month):
        months.append((year, month))
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1

    return [
        {
            "year": year,
            "month_number": month,
            "month": f"{year}-{month:02d}",
            "month_label": datetime(year, month, 1).strftime("%b %Y"),
            "subcategory_id": subcategory_id,
            "subcategory": subcategory,
            "amount": monthly_amounts.get((year, month, subcategory_id), 0)
        }
        for year, month in months
        for subcategory_id, subcategory in subcategories.items()
    ]

@router.get("/cash-flow")
def cash_flow_report(
    from_date: str,
    to_date: str,
    account_id: int = None,
    include_in_reports: bool = False,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    start_date = datetime.strptime(from_date, "%Y-%m-%d").date()
    end_date = datetime.strptime(to_date, "%Y-%m-%d").date()

    query = db.query(
        Transaction
    )\
    .filter(
        Transaction.user_id == user_id
    )\
    .filter(
        Transaction.txn_date >= start_date
    ).filter(
        Transaction.txn_date <= end_date
    )

    if not include_in_reports:
        query = query.filter(
            Transaction.category.has(
                Category.include_in_reports == True
            )
        )

    if account_id:
        query = query.filter(
            Transaction.account_id == account_id
        )

    query = query.order_by(
        Transaction.txn_date.asc()
    )
    transactions = query.all()
    running_balance = 0
    result = []
    for txn in transactions:
        inflow = (
            float(txn.amount)
            if txn.amount > 0
            else 0
        )

        outflow = (
            abs(float(txn.amount))
            if txn.amount < 0
            else 0
        )

        running_balance += (
            inflow - outflow
        )

        result.append({
            "date":
                txn.txn_date.strftime(
                    "%d-%b-%Y"
                ),
            "description":
                txn.description,
            "inflow": inflow,
            "outflow": outflow,
            "balance": running_balance
        })

    return result