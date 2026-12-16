from app.services.default_data_service import create_default_data
from app.dependencies import get_current_user
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models.models import User, RefreshToken
from app.schemas.schemas import RefreshRequest, RegisterRequest, UserCreate, UserLogin
from app.auth import hash_password, verify_password, create_access_token
import secrets
from datetime import datetime, timedelta

router = APIRouter()
ACCESS_TOKEN_EXPIRE_MINUTES = 30
REFRESH_TOKEN_EXPIRE_DAYS = 1
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.post("/register")
def register(user: RegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == user.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="User already exists")

    new_user = User(
        first_name=user.first_name,
        last_name=user.last_name,
        mobile=user.mobile,
        email=user.email,
        password_hash=hash_password(user.password),
        currency="INR",
        financial_year_start_month=4,
        is_active=True
    )
    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        create_default_data(
            db,
            new_user.id
        )
    except Exception as e:
        db.rollback()
        print(e)
        raise

    return {"message": "User created"}


@router.post("/login")
def login(user: UserLogin, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.email == user.email).first()

    if not db_user or not verify_password(user.password, db_user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token({"user_id": db_user.id})
    refresh_token = create_refresh_token()

    db.add(
        RefreshToken(
            user_id=db_user.id,
            token=refresh_token,
            expires_at=
                datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
        )
    )
    db.commit()

    return {
        "access_token": token,
        "refresh_token": refresh_token,
        "user": {
            "email": db_user.email,
            "first_name": db_user.first_name,
            "last_name": db_user.last_name,
            "currency": db_user.currency
        }
    }

@router.post(
    "/refresh"
)
def refresh_token(request: RefreshRequest,db: Session = Depends(get_db)):   
    token_record = (
        db.query(RefreshToken)
        .filter(
            RefreshToken.token == request.refresh_token
        )
        .first()
    )
    print(token_record);
    if not token_record:
        raise HTTPException(
            401,
            "Invalid refresh token"
        )
    if (token_record.expires_at < datetime.utcnow()):
        db.delete(
            token_record
        )
        db.commit()
        raise HTTPException(
            401,
            "Refresh token expired"
        )
    
    user = db.query(User)\
        .filter(
            User.id ==
            token_record.user_id
        )\
        .first()
    
    new_access_token =create_access_token({"user_id": user.id})
    return {
        "access_token": new_access_token
    }

def create_refresh_token():
    return secrets.token_urlsafe(64)

@router.post(
    "/logout"
)
def logout(
    request:
        RefreshRequest,
    db: Session =
        Depends(get_db)
):
    token_record = (
        db.query(RefreshToken)
        .filter(
            RefreshToken.token == request.refresh_token
        )
        .first()
    )
    if token_record:
        db.delete(
            token_record
        )
        db.commit()
    return {
        "message": "Logged out successfully"
    }