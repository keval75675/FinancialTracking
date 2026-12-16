import uuid

from sqlalchemy import Column
from sqlalchemy import Date
from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import Integer
from sqlalchemy import JSON
from sqlalchemy import String
from sqlalchemy import Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from app.database import Base


class InvestmentImport(Base):

    __tablename__ = "investment_imports"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id = Column(Integer, ForeignKey("users.id"))

    source = Column(
        String(20),
        nullable=False,
    )

    file_name = Column(
        String(255),
    )

    statement_hash = Column(
        String(64),
    )

    statement_from = Column(
        Date,
    )

    statement_to = Column(
        Date,
    )

    investor_name = Column(
        String(200),
    )

    accounts_found = Column(
        Integer,
        nullable=False,
        default=0,
    )

    holdings_found = Column(
        Integer,
        nullable=False,
        default=0,
    )

    transactions_found = Column(
        Integer,
        nullable=False,
        default=0,
    )

    accounts_created = Column(
        Integer,
        nullable=False,
        default=0,
    )

    investments_created = Column(
        Integer,
        nullable=False,
        default=0,
    )

    holdings_created = Column(
        Integer,
        nullable=False,
        default=0,
    )

    holdings_updated = Column(
        Integer,
        nullable=False,
        default=0,
    )

    holdings_closed = Column(
        Integer,
        nullable=False,
        default=0,
    )

    transactions_imported = Column(
        Integer,
        nullable=False,
        default=0,
    )

    warnings = Column(
        JSON,
    )

    status = Column(
        String(20),
        nullable=False,
    )

    error_message = Column(
        Text,
    )

    duration_ms = Column(
        Integer,
    )

    import_version = Column(
        Integer,
        nullable=False,
        default=1,
    )

    started_at = Column(
        DateTime,
    )

    completed_at = Column(
        DateTime,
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

    user = relationship("User")