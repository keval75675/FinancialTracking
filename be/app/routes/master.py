from http.client import HTTPException
from operator import or_
from app.schemas.schemas import AccountCreate, CategoryCreate, SubCategoryCreate, TypeCreate
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models.models import Category, SubCategory, Account, Type
from app.dependencies import get_current_user

router = APIRouter()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# -------- TYPES --------
@router.get("/types")
def get_types(user_id: int = Depends(get_current_user),db: Session = Depends(get_db)):
    return db.query(Type).filter(
        or_(
            Type.is_system == True,
            Type.user_id == user_id
        )
    ).order_by(Type.name).all()

@router.post("/types")
def add_type(
    model: TypeCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = Type(
        name=model.name,
        user_id=user_id,
        is_system=False
    )
    db.add(entity)
    db.commit()
    return entity

@router.put("/types/{id}")
def update_type(
    id: int,
    model: TypeCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = db.query(Type).filter(
        Type.id == id and Type.user_id == user_id
    ).first()
    entity.name = model.name
    db.commit()
    return entity

@router.delete("/types/{id}")
def delete_type(
    id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = db.query(Type).filter(
        Type.id == id and Type.user_id == user_id
    ).first()
    if entity.is_system:
        raise HTTPException(
            400,
            "System type cannot be deleted"
        )
    db.delete(entity)
    db.commit()
    return True

# -------- CATEGORIES --------
@router.get("/categories")
def get_categories(user_id: int = Depends(get_current_user), db: Session = Depends(get_db)):
    categories= db.query(Category).filter(
        or_(
            Category.user_id == user_id,
            Category.user_id == None
        )
    ).order_by(Category.name).all()
    result = [];
    for txn in categories:

        result.append({
            "id": txn.id,
            "name": txn.name,
            "type_id": txn.type_id,
            "include_in_reports": txn.include_in_reports,
            "type_name":
                txn.type.name
                if txn.type else None,
        })
    return result

@router.post("/categories")
def add_category(
    model: CategoryCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = Category(
        name=model.name,
        type_id=model.type_id,
        user_id=user_id,
        include_in_reports=model.include_in_reports
    )
    db.add(entity)
    db.commit()
    db.refresh(entity)
    return entity

@router.put("/categories/{id}")
def update_category(
    id: int,
    model: CategoryCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = db.query(Category).filter(
        Category.id == id and Category.user_id == user_id
    ).first()
    if not entity:
        raise HTTPException(
            404,
            "Category not found"
        )
    entity.name = model.name
    entity.type_id = model.type_id
    entity.include_in_reports = model.include_in_reports
    db.commit()
    return entity

@router.delete("/categories/{id}")
def delete_category(
    id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = db.query(Category).filter(
        Category.id == id and Category.user_id == user_id
    ).first()
    if not entity:
        raise HTTPException(
            404,
            "Category not found"
        )
    db.delete(entity)
    db.commit()
    return True

# -------- SUBCATEGORIES --------
@router.get("/subcategories")
def get_subcategories(user_id: int = Depends(get_current_user), db: Session = Depends(get_db)):
    subCategories = db.query(SubCategory).filter(
        SubCategory.category.has(Category.user_id == user_id)
    ).order_by(SubCategory.name).all()

    result = [];
    for txn in subCategories:
        result.append({
            "id": txn.id,
            "name": txn.name,
            "category_id": txn.category_id,
            "category_name":
                txn.category.name
                if txn.category else None,
            "keywords": txn.keywords
        })
    return result

@router.post("/subcategories")
def add_subcategory(
    model: SubCategoryCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = SubCategory(
        name=model.name,
        category_id=model.category_id,
        user_id=user_id,
        keywords=model.keywords
    )
    db.add(entity)
    db.commit()
    return entity

@router.put("/subcategories/{id}")
def update_subcategory(
    id: int,
    model: SubCategoryCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = db.query(SubCategory).filter(
        SubCategory.id == id and SubCategory.category.user_id == user_id
    ).first()
    entity.name = model.name
    entity.category_id = model.category_id
    entity.keywords = model.keywords
    db.commit()
    return entity

@router.delete("/subcategories/{id}")
def delete_subcategory(
    id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = db.query(SubCategory).filter(
        SubCategory.id == id and SubCategory.category.user_id == user_id
    ).first()
    db.delete(entity)
    db.commit()
    return True

# -------- ACCOUNTS --------
@router.get("/accounts")
def get_accounts(user_id: int = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Account).filter(Account.user_id == user_id).all()


@router.get("/accounts/balances")
def get_accounts_with_balance(account_id:int = None, user_id: int = Depends(get_current_user), db: Session = Depends(get_db)):
    query = db.query(Account).filter(Account.user_id == user_id)
    if account_id:
        query = query.filter(
            Account.id == account_id
        )
    accounts = query.all()
    result = []
    for a in accounts:
        result.append({
            "id": a.id,
            "name": a.name,
            "current_balance": float(a.current_balance or 0)
        })
    return result

@router.post("/accounts")
def add_account(
    model: AccountCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = Account(
        name=model.name,
        user_id=user_id,
        opening_balance=model.opening_balance,
        current_balance=model.current_balance
    )
    db.add(entity)
    db.commit()
    return entity

@router.put("/accounts/{id}")
def update_account(
    id: int,
    model: AccountCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = db.query(Account).filter(
        Account.id == id and Account.user_id == user_id
    ).first()
    entity.name = model.name
    entity.opening_balance = model.opening_balance
    entity.current_balance = model.current_balance
    db.commit()
    return entity

@router.delete("/accounts/{id}")
def delete_account(
    id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user)
):
    entity = db.query(Account).filter(
        Account.id == id and Account.user_id == user_id
    ).first()
    db.delete(entity)
    db.commit()
    return True

