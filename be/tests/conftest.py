import os
import uuid

# Must be set before app.database is imported (it builds the engine on import)
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.dependencies import get_current_user

# Import every model so relationships / foreign keys resolve
from app.models import models  # noqa: F401  (User, Account, ...)
from app.models import investment_account  # noqa: F401
from app.models import investment_master  # noqa: F401
from app.models import investment_transaction  # noqa: F401
from app.models import investment_holding  # noqa: F401
from app.models import fixed_deposit  # noqa: F401
from app.models import recurring_transaction  # noqa: F401
from app.models import budget  # noqa: F401
from app.models import liability  # noqa: F401
from app.models import provident_fund  # noqa: F401
from app.models import market_data  # noqa: F401

from app.models.models import Account, Category, SubCategory, Type, User
from app.models.investment_account import InvestmentAccount
from app.routes import budget as budget_routes
from app.routes import financial_overview as financial_overview_routes
from app.routes import fixed_deposit as fixed_deposit_routes
from app.routes import investment_holding as investment_holding_routes
from app.routes import investment_master as investment_master_routes
from app.routes import market_data as market_data_routes
from app.routes import liability as liability_routes
from app.routes import provident_fund as provident_fund_routes
from app.routes import recurring_transaction as recurring_transaction_routes
from app.routes import transactions as transaction_routes

TEST_USER_ID = 1
OTHER_USER_ID = 2


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)


@pytest.fixture()
def db_session(engine):
    TestingSession = sessionmaker(bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def seed(db_session):
    """Creates two users, each with one investment account."""
    user = User(id=TEST_USER_ID, email="me@test.com", password_hash="x", first_name="Test")
    other = User(id=OTHER_USER_ID, email="other@test.com", password_hash="x", first_name="Other")
    db_session.add_all([user, other])
    db_session.flush()

    account = InvestmentAccount(
        id=uuid.uuid4(),
        name="SBI FD Account",
        account_type="FD",
        provider_name="State Bank of India",
        user_id=TEST_USER_ID,
    )
    other_account = InvestmentAccount(
        id=uuid.uuid4(),
        name="Other Bank",
        account_type="FD",
        provider_name="HDFC",
        user_id=OTHER_USER_ID,
    )
    db_session.add_all([account, other_account])

    # Expense tracking master data (types / categories / bank account)
    expense_type = Type(id=1, name="Expense", is_system=True)
    income_type = Type(id=2, name="Income", is_system=True)
    db_session.add_all([expense_type, income_type])
    db_session.flush()

    food = Category(id=1, name="Food", type_id=expense_type.id, user_id=TEST_USER_ID)
    household = Category(id=2, name="Household", type_id=expense_type.id, user_id=TEST_USER_ID)
    salary = Category(id=3, name="Salary", type_id=income_type.id, user_id=TEST_USER_ID)
    db_session.add_all([food, household, salary])
    db_session.flush()

    groceries = SubCategory(id=1, name="Groceries", category_id=food.id, user_id=TEST_USER_ID)
    dining = SubCategory(id=2, name="Dining Out", category_id=food.id, user_id=TEST_USER_ID)
    cleaning = SubCategory(id=3, name="Cleaning", category_id=household.id, user_id=TEST_USER_ID)
    db_session.add_all([groceries, dining, cleaning])

    bank_account = Account(
        id=1,
        name="HDFC Savings",
        user_id=TEST_USER_ID,
        opening_balance=10000,
        current_balance=10000,
    )
    db_session.add(bank_account)
    db_session.commit()

    return {
        "account_id": str(account.id),
        "other_account_id": str(other_account.id),
        "expense_type_id": expense_type.id,
        "income_type_id": income_type.id,
        "food_id": food.id,
        "household_id": household.id,
        "salary_id": salary.id,
        "groceries_id": groceries.id,
        "dining_id": dining.id,
        "cleaning_id": cleaning.id,
        "bank_account_id": bank_account.id,
    }


@pytest.fixture()
def client(engine, seed):
    TestingSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    def override_user():
        return TEST_USER_ID

    app = FastAPI()
    app.include_router(
        fixed_deposit_routes.router,
        prefix="/fixed-deposits",
        tags=["Fixed Deposits"],
    )
    app.include_router(
        transaction_routes.router,
        prefix="/transactions",
        tags=["Transactions"],
    )
    app.include_router(
        recurring_transaction_routes.router,
        prefix="/recurring-transactions",
        tags=["Recurring Transactions"],
    )
    app.include_router(
        budget_routes.router,
        prefix="/budgets",
        tags=["Budgets"],
    )
    app.include_router(
        liability_routes.router,
        prefix="/liabilities",
        tags=["Liabilities"],
    )
    app.include_router(
        financial_overview_routes.router,
        prefix="/financial-overview",
        tags=["Financial Overview"],
    )
    app.include_router(
        provident_fund_routes.router,
        prefix="/provident-funds",
        tags=["Provident Funds"],
    )
    app.include_router(
        investment_master_routes.router,
        prefix="/investments",
        tags=["Investments"],
    )
    app.include_router(
        investment_holding_routes.router,
        prefix="/investment-holdings",
        tags=["Investment Holdings"],
    )
    app.include_router(
        market_data_routes.router,
        prefix="/market-data",
        tags=["Market Data"],
    )
    app.dependency_overrides[fixed_deposit_routes.get_db] = override_get_db
    app.dependency_overrides[budget_routes.get_db] = override_get_db
    app.dependency_overrides[liability_routes.get_db] = override_get_db
    app.dependency_overrides[transaction_routes.get_db] = override_get_db
    app.dependency_overrides[recurring_transaction_routes.get_db] = override_get_db
    app.dependency_overrides[financial_overview_routes.get_db] = override_get_db
    app.dependency_overrides[provident_fund_routes.get_db] = override_get_db
    app.dependency_overrides[investment_master_routes.get_db] = override_get_db
    app.dependency_overrides[investment_holding_routes.get_db] = override_get_db
    app.dependency_overrides[market_data_routes.get_db] = override_get_db
    # jobs run in the background open their own sessions
    app.dependency_overrides[market_data_routes.get_session_factory] = lambda: TestingSession
    app.dependency_overrides[get_current_user] = override_user

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def fd_payload(seed):
    return {
        "investment_account_id": seed["account_id"],
        "name": "SBI 1 Year FD",
        "fd_number": "FD-1001",
        "principal_amount": "100000",
        "interest_rate": "7.5",
        "tenure_months": 12,
        "tenure_days": 0,
        "compounding_frequency": "QUARTERLY",
        "interest_payout": "CUMULATIVE",
        "start_date": "2025-01-15",
        "auto_renew": False,
        "nominee": "Spouse",
        "remarks": "Emergency fund",
    }


@pytest.fixture()
def recurring_payload(seed):
    return {
        "name": "House Rent",
        "description": "Rent - Flat 101",
        "amount": "-15000",
        "type_id": seed["expense_type_id"],
        "category_id": seed["household_id"],
        "subcategory_id": seed["cleaning_id"],
        "account_id": seed["bank_account_id"],
        "frequency": "MONTHLY",
        "interval_count": 1,
        "day_of_month": 5,
        "start_date": "2025-01-01",
        "remarks": "Paid to landlord",
    }


@pytest.fixture()
def budget_payload(seed):
    return {
        "name": "Household Budget",
        "period_type": "MONTHLY",
        "start_date": "2025-01-01",
        "expected_income": "80000",
        "alert_percentage": 80,
        "remarks": "Family expenses",
        "items": [
            # whole category
            {
                "category_id": seed["household_id"],
                "amount": "5000",
            },
            # Food is budgeted by sub category
            {
                "category_id": seed["food_id"],
                "subcategory_id": seed["groceries_id"],
                "amount": "12000",
                "remarks": "Monthly groceries",
            },
            {
                "category_id": seed["food_id"],
                "subcategory_id": seed["dining_id"],
                "amount": "3000",
            },
        ],
    }


@pytest.fixture()
def liability_payload():
    # 10 lakh home loan @ 8.5% (reducing) for 20 years - EMI 8678.24
    return {
        "name": "SBI Home Loan",
        "liability_type": "HOME_LOAN",
        "lender_name": "State Bank of India",
        "account_number": "HL-1001",
        "principal_amount": "1000000",
        "interest_rate": "8.5",
        "interest_type": "REDUCING",
        "start_date": "2025-01-10",
        "tenure_months": 240,
        "first_emi_date": "2025-02-05",
        "remarks": "Flat 101",
    }
