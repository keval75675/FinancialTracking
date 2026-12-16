from datetime import date

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.constants.investment_transaction_type import (
    MANUAL_SOURCE,
    InvestmentTransactionType,
)
from app.models.investment_holding import InvestmentHolding
from app.models.investment_transaction import InvestmentTransaction
from app.schemas.investment_holding_transaction import (
    InvestmentHoldingTransactionCreate,
    InvestmentHoldingTransactionUpdate,
)
from app.services.investment_holding_service import InvestmentHoldingService
from app.utils.holding_payment_calculator import (
    ZERO,
    apply_payment,
    position,
    reverse_payment,
)
from app.utils.investment_type import type_info


class InvestmentHoldingTransactionService:
    """
    Manual payments of a holding - stored in investment_transactions with
    investment_holding_id set (rows imported from a CAS statement have
    none and are not listed here).

    Every payment changes the holding right away (same commit):
      BUY / SELL            MARKET types (gold grams, NPS units)
      DEPOSIT / WITHDRAWAL  VALUE types (SSY, NSC ...)
    Editing a payment reverses it and applies it again; deleting it
    reverses it (app/utils/holding_payment_calculator.py). The bank
    balance is not touched - record the bank debit / credit as a normal
    transaction.

    Mutual fund and stock holdings take no payments - the CAS import keeps
    them up to date.
    """

    # -----------------------------
    # Mapping
    # -----------------------------
    @staticmethod
    def map_transaction(item: InvestmentTransaction):
        return {
            "id": item.id,
            "investment_holding_id": item.investment_holding_id,
            "investment_account_id": item.investment_account_id,
            "investment_id": item.investment_id,
            "transaction_date": item.transaction_date,
            "transaction_type": item.transaction_type,
            "units": item.units,
            "price": item.price,
            "amount": item.amount,
            "cost_amount": item.cost_amount,
            "reference_no": item.reference_no,
            "remarks": item.remarks,
            "import_source": item.import_source,
            "user_id": item.user_id,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
        }

    @staticmethod
    def map_result(db: Session, holding: InvestmentHolding, item: InvestmentTransaction):
        """The payment and the holding after it."""
        return {
            **InvestmentHoldingTransactionService.map_transaction(item),
            "holding": InvestmentHoldingService.get_mapped(db, holding.id, holding.user_id),
        }

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def get_all(db: Session, holding: InvestmentHolding):
        """Newest first."""
        items = (
            db.query(InvestmentTransaction)
            .filter(InvestmentTransaction.investment_holding_id == holding.id)
            .order_by(
                InvestmentTransaction.transaction_date.desc(),
                InvestmentTransaction.created_at.desc(),
            )
            .all()
        )
        return [
            InvestmentHoldingTransactionService.map_transaction(item)
            for item in items
        ]

    @staticmethod
    def get_by_id(db: Session, holding: InvestmentHolding, transaction_id):
        return (
            db.query(InvestmentTransaction)
            .filter(
                InvestmentTransaction.id == transaction_id,
                InvestmentTransaction.investment_holding_id == holding.id,
            )
            .first()
        )

    # -----------------------------
    # Validation
    # -----------------------------
    @staticmethod
    def ensure_allows_payments(holding: InvestmentHolding):
        info = type_info(holding.investment.investment_type)
        if not info["allows_payments"]:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{info['label']} holdings take no payments - they are updated "
                    "from the CAS statement or by editing the holding."
                ),
            )
        return info

    @staticmethod
    def validate(holding: InvestmentHolding, data, today: date | None = None):
        today = today or date.today()
        info = InvestmentHoldingTransactionService.ensure_allows_payments(holding)

        allowed = InvestmentTransactionType.PAYMENTS[info["valuation_mode"]]
        if data.transaction_type not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"{info['label']} payments are {' / '.join(allowed)}.",
            )
        if data.transaction_date > today:
            raise HTTPException(
                status_code=400,
                detail="Payment date cannot be in the future.",
            )
        return info

    # -----------------------------
    # Holding maths
    # -----------------------------
    @staticmethod
    def position_of(holding: InvestmentHolding):
        return position(holding.units, holding.average_price, holding.current_price)

    @staticmethod
    def run(function, *args):
        """Calculator error (more taken out than held) -> 400."""
        try:
            return function(*args)
        except ValueError as error:
            raise HTTPException(
                status_code=400,
                detail=str(error),
            )

    @staticmethod
    def reverse(holding_position: dict, valuation_mode: str, item: InvestmentTransaction):
        return InvestmentHoldingTransactionService.run(
            reverse_payment,
            holding_position,
            valuation_mode,
            item.transaction_type,
            item.units,
            item.amount,
            item.cost_amount,
        )

    @staticmethod
    def apply(holding_position: dict, valuation_mode: str, data):
        return InvestmentHoldingTransactionService.run(
            apply_payment,
            holding_position,
            valuation_mode,
            data.transaction_type,
            data.units or ZERO,
            data.amount,
        )

    @staticmethod
    def store(holding: InvestmentHolding, holding_position: dict):
        """New units / prices on the holding, with its amounts recalculated."""
        calculated = InvestmentHoldingService.calculate(
            holding_position["units"],
            holding_position["average_price"],
            holding_position["current_price"],
        )
        holding.units = holding_position["units"]
        holding.average_price = holding_position["average_price"]
        holding.current_price = holding_position["current_price"]
        for key, value in calculated.items():
            setattr(holding, key, value)

    @staticmethod
    def fill(item: InvestmentTransaction, data, cost_amount):
        item.transaction_date = data.transaction_date
        item.transaction_type = data.transaction_type
        item.units = data.units or ZERO
        item.price = data.price or ZERO
        item.amount = data.amount
        item.cost_amount = cost_amount
        item.reference_no = data.reference_no
        item.remarks = data.remarks

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(
        db: Session,
        holding: InvestmentHolding,
        data: InvestmentHoldingTransactionCreate,
        user_id,
        today: date | None = None,
    ):
        info = InvestmentHoldingTransactionService.validate(holding, data, today)
        after = InvestmentHoldingTransactionService.apply(
            InvestmentHoldingTransactionService.position_of(holding),
            info["valuation_mode"],
            data,
        )

        item = InvestmentTransaction(
            investment_account_id=holding.investment_account_id,
            investment_id=holding.investment_id,
            investment_holding_id=holding.id,
            import_source=MANUAL_SOURCE,
            user_id=user_id,
        )
        InvestmentHoldingTransactionService.fill(item, data, after["cost_amount"])
        InvestmentHoldingTransactionService.store(holding, after)

        db.add(item)
        db.commit()
        db.refresh(item)
        return InvestmentHoldingTransactionService.map_result(db, holding, item)

    @staticmethod
    def update(
        db: Session,
        holding: InvestmentHolding,
        transaction_id,
        data: InvestmentHoldingTransactionUpdate,
        user_id,
        today: date | None = None,
    ):
        item = InvestmentHoldingTransactionService.get_by_id(db, holding, transaction_id)
        if item is None:
            return None

        info = InvestmentHoldingTransactionService.validate(holding, data, today)
        without = InvestmentHoldingTransactionService.reverse(
            InvestmentHoldingTransactionService.position_of(holding),
            info["valuation_mode"],
            item,
        )
        after = InvestmentHoldingTransactionService.apply(without, info["valuation_mode"], data)

        InvestmentHoldingTransactionService.fill(item, data, after["cost_amount"])
        InvestmentHoldingTransactionService.store(holding, after)
        db.commit()
        db.refresh(item)
        return InvestmentHoldingTransactionService.map_result(db, holding, item)

    @staticmethod
    def delete(db: Session, holding: InvestmentHolding, transaction_id):
        """The holding without the payment - None when the payment is not found."""
        item = InvestmentHoldingTransactionService.get_by_id(db, holding, transaction_id)
        if item is None:
            return None

        info = type_info(holding.investment.investment_type)
        without = InvestmentHoldingTransactionService.reverse(
            InvestmentHoldingTransactionService.position_of(holding),
            info["valuation_mode"],
            item,
        )
        InvestmentHoldingTransactionService.store(holding, without)
        db.delete(item)
        db.commit()
        return InvestmentHoldingService.get_mapped(db, holding.id, holding.user_id)
