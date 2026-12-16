import uuid
from sqlalchemy.orm import relationship
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from app.constants.market_data import (
    DataSource,
    OptionType,
    PlanType,
    PriceSource,
)
from app.database import Base


def in_list(column: str, values: list[str]) -> str:
    """SQL "column IN ('A', 'B')" of a constants list."""
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


# Shared masters only (user_id empty) - a private copy never clashes
SHARED_ONLY = "user_id IS NULL"


class InvestmentMaster(Base):
    """
    Instrument held: a fund, a stock, a gold form, a saving scheme account
    (e.g. "SSY - Aanya"). investment_type: see app/constants/investment_type.py.

    user_id empty = shared (CAS import / market data / existing rows), set
    = private to the user (created from the screens).

    Market data (MF / STOCK only - app/constants/market_data.py):
      identifiers   amfi_code / isin_reinvest (funds), nse_symbol /
                    bse_code / nse_series / bse_group (stocks)
      exchange      STOCK: exchange the price is taken from (NSE / BSE)
      last_price    latest NAV / close, with its date, the close before
                    it and its source - the price of every MF / STOCK
                    holding of the master
      data_source   MANUAL / CAS / AMFI / NSE / BSE

    Database scripts: database/gold_saving_schemes.sql,
    database/market_data.sql
    """

    __tablename__ = "investment_master"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    investment_type = Column(String(20), nullable=False)
    code = Column(String(50), nullable=False)
    name = Column(String(250), nullable=False)
    isin = Column(String(30))
    amc_name = Column(String(150))
    exchange = Column(String(20))
    category = Column(String(100))
    sector = Column(String(100))
    currency = Column(String(10), default="INR")
    is_active = Column(Boolean, default=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
    )

    # -----------------------------
    # Identifiers (market data)
    # -----------------------------
    # AMFI scheme code (funds)
    amfi_code = Column(String(20))
    # ISIN of the IDCW reinvestment option of the scheme (funds)
    isin_reinvest = Column(String(30))
    # Open Ended / Close Ended / Interval Fund Schemes (funds)
    scheme_type = Column(String(100))
    # DIRECT / REGULAR (funds)
    plan_type = Column(String(10))
    # GROWTH / IDCW (funds)
    option_type = Column(String(10))
    # NSE trading symbol and series (EQ, BE, SM ...)
    nse_symbol = Column(String(30))
    nse_series = Column(String(10))
    # BSE scrip code and group (A, B, T, X ...)
    bse_code = Column(String(20))
    bse_group = Column(String(10))

    # MANUAL / CAS / AMFI / NSE / BSE
    data_source = Column(
        String(10),
        nullable=False,
        default=DataSource.MANUAL,
        server_default=DataSource.MANUAL,
    )

    # -----------------------------
    # Latest price (MF / STOCK)
    # -----------------------------
    last_price = Column(Numeric(18, 6))
    last_price_date = Column(Date)
    # Close / NAV of the trading day before last_price_date (day change)
    previous_close = Column(Numeric(18, 6))
    price_source = Column(String(10))

    # Last time a market data job saw it in its list
    last_synced_at = Column(DateTime(timezone=True))
    # First day it was missing from its list (deactivated after some days)
    missing_since = Column(Date)
    # Oldest price loaded in investment_price_history
    history_from = Column(Date)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
    transactions = relationship(
        "InvestmentTransaction",
        back_populates="investment",
        cascade="all, delete-orphan",
    )
    __table_args__ = (
        Index("ix_investment_master_user_id", "user_id"),
        # Matching by ISIN (market data, CAS import) - case-insensitive
        Index("ix_investment_master_isin", func.upper(isin)),
        # Listing / search of the master page
        Index("ix_investment_master_type_name", "investment_type", "name"),
        # One shared master per identifier
        Index(
            "ux_investment_master_amfi_code",
            "amfi_code",
            unique=True,
            postgresql_where=text(f"{SHARED_ONLY} AND amfi_code IS NOT NULL"),
            sqlite_where=text(f"{SHARED_ONLY} AND amfi_code IS NOT NULL"),
        ),
        Index(
            "ux_investment_master_nse_symbol",
            "nse_symbol",
            unique=True,
            postgresql_where=text(f"{SHARED_ONLY} AND nse_symbol IS NOT NULL"),
            sqlite_where=text(f"{SHARED_ONLY} AND nse_symbol IS NOT NULL"),
        ),
        Index(
            "ux_investment_master_bse_code",
            "bse_code",
            unique=True,
            postgresql_where=text(f"{SHARED_ONLY} AND bse_code IS NOT NULL"),
            sqlite_where=text(f"{SHARED_ONLY} AND bse_code IS NOT NULL"),
        ),
        CheckConstraint(
            in_list("data_source", DataSource.ALL),
            name="ck_investment_master_data_source",
        ),
        CheckConstraint(
            f"plan_type IS NULL OR {in_list('plan_type', PlanType.ALL)}",
            name="ck_investment_master_plan_type",
        ),
        CheckConstraint(
            f"option_type IS NULL OR {in_list('option_type', OptionType.ALL)}",
            name="ck_investment_master_option_type",
        ),
        # The latest price comes with its date and source - or none of
        # them. IS NOT NULL is spelled out: a NULL compared (> 0, IN) is
        # unknown, and a CHECK that is unknown passes.
        CheckConstraint(
            "(last_price IS NULL AND last_price_date IS NULL"
            " AND price_source IS NULL AND previous_close IS NULL)"
            " OR (last_price IS NOT NULL AND last_price > 0"
            " AND last_price_date IS NOT NULL"
            f" AND price_source IS NOT NULL AND {in_list('price_source', PriceSource.ALL)}"
            " AND (previous_close IS NULL OR previous_close > 0))",
            name="ck_investment_master_price",
        ),
    )