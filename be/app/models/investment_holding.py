import uuid

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base


class InvestmentHolding(Base):
    """
    A holding of an investment in an investment account.

    current_price / current_value / profit_loss / profit_percentage are
    stored for GOLD / NPS / VALUE types only - MF / STOCK holdings are
    valued from the price of their investment master (market data) and
    keep them empty (no default: an empty value stays empty).
    Database script: database/market_data_holding_prices.sql
    """

    __tablename__ = "investment_holdings"
    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    investment_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey("investment_accounts.id"),
        nullable=False,
    )
    investment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("investment_master.id"),
        nullable=False,
    )
    holding_type = Column(
        String(20),
        default="CURRENT",
    )
    units = Column(
        Numeric(18, 6),
        default=0,
    )
    average_price = Column(
        Numeric(18, 4),
        default=0,
    )
    current_price = Column(
        Numeric(18, 4),
    )
    invested_amount = Column(
        Numeric(18, 2),
        default=0,
    )
    current_value = Column(
        Numeric(18, 2),
    )
    profit_loss = Column(
        Numeric(18, 2),
    )
    profit_percentage = Column(
        Numeric(18, 2),
    )
    remarks = Column(String(500))
    last_updated = Column(DateTime)
    user_id = Column(
        Integer,
        ForeignKey("users.id"),
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
    investment_account = relationship("InvestmentAccount")
    investment = relationship("InvestmentMaster")