from sqlalchemy import UUID, BigInteger
from sqlalchemy import CheckConstraint
from sqlalchemy import Column
from sqlalchemy import Date
from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import Index
from sqlalchemy import Numeric
from sqlalchemy import String
from sqlalchemy import Text
from sqlalchemy import text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base
import uuid

class InvestmentTransaction(Base):
    """
    Investment transactions: rows imported from a CAS statement and the
    manual payments of a holding.

    Manual payment = investment_holding_id set, import_source "MANUAL":
      DEPOSIT / WITHDRAWAL  VALUE types (SSY, NSC ...)  amount only
      BUY / SELL            MARKET types (GOLD ...)     units x price
    cost_amount is the invested amount the payment added (BUY / DEPOSIT)
    or took out at the average cost (SELL / WITHDRAWAL) - what is given
    back when the payment is edited / deleted (see
    app/utils/holding_payment_calculator.py).
    Deleting the holding deletes its payments. Imported rows have no
    holding and are not checked.

    Database script: database/gold_saving_schemes.sql
    """

    __tablename__ = "investment_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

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

    # Manual payment of this holding (empty for imported rows)
    investment_holding_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "investment_holdings.id",
            ondelete="CASCADE",
            name="fk_investment_transactions_holding",
        ),
        nullable=True,
    )

    transaction_date = Column(
        Date,
        nullable=False,
    )

    transaction_type = Column(
        String(30),
        nullable=False,
    )

    units = Column(
        Numeric(18, 6),
        nullable=False,
        default=0,
    )

    price = Column(
        Numeric(18, 6),
        nullable=False,
        default=0,
    )

    amount = Column(
        Numeric(18, 2),
        nullable=False,
        default=0,
    )

    balance_units = Column(
        Numeric(18, 6),
    )

    # Manual payment: invested amount added / taken out
    cost_amount = Column(
        Numeric(18, 2),
    )

    reference_no = Column(
        String(100),
    )

    remarks = Column(
        Text,
    )

    import_source = Column(
        String(20),
    )

    user_id = Column(
        BigInteger,
        ForeignKey("users.id"),
        nullable=False,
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

    investment_account = relationship(
        "InvestmentAccount",
        back_populates="transactions",
    )

    investment = relationship(
        "InvestmentMaster",
        back_populates="transactions",
    )

    user = relationship(
        "User",
    )
    __table_args__ = (
        # Payments of a holding, by date
        Index(
            "ix_investment_transactions_holding_date",
            "investment_holding_id",
            "transaction_date",
            postgresql_where=text("investment_holding_id IS NOT NULL"),
            sqlite_where=text("investment_holding_id IS NOT NULL"),
        ),
        # Rules of the manual payments - imported rows are not checked
        CheckConstraint(
            "investment_holding_id IS NULL"
            " OR (cost_amount IS NOT NULL AND cost_amount >= 0 AND ("
            "(transaction_type IN ('DEPOSIT', 'WITHDRAWAL') AND amount > 0)"
            " OR (transaction_type IN ('BUY', 'SELL') AND units > 0 AND price > 0 AND amount > 0)"
            "))",
            name="ck_investment_transactions_payment",
        ),
    )