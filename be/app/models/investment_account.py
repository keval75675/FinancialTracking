from sqlalchemy import Column, String, DateTime, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
import uuid
from sqlalchemy.orm import relationship
from app.database import Base

class InvestmentAccount(Base):
    __tablename__ = "investment_accounts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False)
    account_type = Column(String(20), nullable=False)
    provider_name = Column(String(100))
    account_number = Column(String(100))
    notes = Column(String)
    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
    transactions = relationship(
        "InvestmentTransaction",
        back_populates="investment_account",
        cascade="all, delete-orphan",
    )