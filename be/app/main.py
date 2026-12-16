from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.routes import transactions, master, auth, dashboard, investment_account 
from fastapi.security import HTTPBearer
from fastapi.middleware.cors import CORSMiddleware
from app.routes import investment_master
from app.routes import investment_holding
from app.routes import investment_import
from app.routes import fixed_deposit
from app.routes import recurring_transaction
from app.routes import budget
from app.routes import liability
from app.routes import financial_overview
from app.routes import provident_fund
from app.routes import market_data
from app.jobs.recurring_transaction_job import (
    start_recurring_scheduler,
    stop_recurring_scheduler,
)
from app.jobs.market_data_job import (
    start_market_data_scheduler,
    stop_market_data_scheduler,
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Posts due recurring transactions in the background
    scheduler = start_recurring_scheduler()
    # Fund NAVs / stock prices of the day (market data jobs)
    market_data_scheduler = start_market_data_scheduler()
    yield
    await stop_market_data_scheduler(market_data_scheduler)
    await stop_recurring_scheduler(scheduler)

app = FastAPI(lifespan=lifespan)
security = HTTPBearer()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # allow all (for now)
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(transactions.router, prefix="/transactions", tags=["Transactions"])
app.include_router(master.router, prefix="/master")
app.include_router(auth.router, prefix="/auth")
app.include_router(investment_account.router, prefix="/investment-accounts", tags=["Investment Accounts"])
app.include_router( investment_master.router, prefix="/investments", tags=["Investments"])
app.include_router( dashboard.router, prefix="/dashboard", tags=["Dashboard"]) 
app.include_router( investment_holding.router, prefix="/investment-holdings", tags=["Investment Holdings"])
app.include_router( investment_import.router, prefix="/investment-import", tags=["Investment Import"])
app.include_router( fixed_deposit.router, prefix="/fixed-deposits", tags=["Fixed Deposits"])
app.include_router( recurring_transaction.router, prefix="/recurring-transactions", tags=["Recurring Transactions"])
app.include_router( budget.router, prefix="/budgets", tags=["Budgets"])
app.include_router( liability.router, prefix="/liabilities", tags=["Liabilities"])
app.include_router( financial_overview.router, prefix="/financial-overview", tags=["Financial Overview"])
app.include_router( provident_fund.router, prefix="/provident-funds", tags=["Provident Funds"])
app.include_router( market_data.router, prefix="/market-data", tags=["Market Data"])

@app.get("/")
def root():
    return {"message": "API Running"}