from datetime import datetime
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func
from app.constants.investment_type import ValuationMode
from sqlalchemy.orm import Session, joinedload
from app.models.investment_holding import InvestmentHolding
from app.models.investment_account import InvestmentAccount
from app.models.investment_master import InvestmentMaster
from app.models.investment_transaction import InvestmentTransaction
from app.schemas.investment_holding import (
    InvestmentHoldingCreate,
    InvestmentHoldingUpdate,
)
from app.services.investment_master_service import InvestmentMasterService
from app.utils.holding_payment_calculator import value_position
from app.utils.holding_valuation import market_valuation, valued_at
from app.utils.investment_type import type_info


class InvestmentHoldingService:
    """
    Current holdings. How a holding is entered depends on the type of its
    investment (app/constants/investment_type.py):
    - MARKET (MF / STOCK / GOLD / NPS): units x prices.
    - VALUE (SSY / NSC / KVP / SCSS / PO_RD / LIC / OTHER): invested
      amount and current value, stored as units = 1, average_price =
      invested, current_price = value - invested_amount / current_value /
      profit are then calculated the same way for every holding.
    - MF / STOCK (priced by the market data): units and average cost only
      - the price is the latest NAV / close of the investment master
      (app/utils/holding_valuation.py), current_price / current_value /
      profit are never stored. No price yet: worth 0.
    Manual payments: InvestmentHoldingTransactionService.
    """

    @staticmethod
    def valuation_of(item: InvestmentHolding, info: dict) -> dict:
        """
        Price / value of the holding: the master's latest price for MF /
        STOCK, the stored amounts for every other type.
        """
        master = item.investment
        if info["priced_by_market_data"]:
            return {
                **market_valuation(
                    item.units,
                    item.average_price,
                    item.invested_amount,
                    master.last_price,
                    master.previous_close,
                ),
                "price_date": master.last_price_date,
                "price_source": master.price_source,
                "previous_close": master.previous_close,
                "valued_at": valued_at(master.last_price_date),
            }
        return {
            "current_price": item.current_price,
            "invested_amount": item.invested_amount,
            "current_value": item.current_value,
            "profit_loss": item.profit_loss,
            "profit_percentage": item.profit_percentage,
            "day_change": None,
            "day_change_percentage": None,
            "has_price": True,
            "price_date": item.last_updated.date() if item.last_updated else None,
            "price_source": None,
            "previous_close": None,
            "valued_at": item.last_updated,
        }

    @staticmethod
    def map_holding(item: InvestmentHolding, payments_count: int = 0):
        info = type_info(item.investment.investment_type)
        return {
            "id": item.id,
            "investment_account_id": item.investment_account_id,
            "investment_id": item.investment_id,
            "units": item.units,
            "average_price": item.average_price,
            **InvestmentHoldingService.valuation_of(item, info),
            "priced_by_market_data": info["priced_by_market_data"],
            "remarks": item.remarks,
            "last_updated": item.last_updated,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "account_name": item.investment_account.name,
            "investment_name": item.investment.name,
            "investment_code": item.investment.code,
            "investment_type": item.investment.investment_type,
            "category": item.investment.category,
            "sector": item.investment.sector,
            "exchange": item.investment.exchange,
            "currency": item.investment.currency,
            "type_label": info["label"],
            "valuation_mode": info["valuation_mode"],
            "net_worth_component": info["net_worth_component"],
            "allows_payments": info["allows_payments"],
            "payments_count": payments_count,
        }

    @staticmethod
    def calculate(
        units: Decimal,
        average_price: Decimal,
        current_price: Decimal,
    ):
        invested_amount = units * average_price
        current_value = units * current_price
        profit_loss = current_value - invested_amount
        profit_percentage = Decimal("0")

        if invested_amount > 0:
            profit_percentage = (
                profit_loss / invested_amount
            ) * Decimal("100")

        return {
            "invested_amount": invested_amount,
            "current_value": current_value,
            "profit_loss": profit_loss,
            "profit_percentage": profit_percentage,
        }

    @staticmethod
    def payment_counts(db: Session, holding_ids) -> dict:
        """{holding id: manual payments}"""
        if not holding_ids:
            return {}
        rows = (
            db.query(
                InvestmentTransaction.investment_holding_id,
                func.count(InvestmentTransaction.id),
            )
            .filter(InvestmentTransaction.investment_holding_id.in_(holding_ids))
            .group_by(InvestmentTransaction.investment_holding_id)
            .all()
        )
        return {holding_id: count for holding_id, count in rows}

    @staticmethod
    def get_all(
        db: Session,
        user_id,
        account_id=None,
        investment_type=None,
        search=None,
    ):
        query = (
            db.query(InvestmentHolding)
            .options(
                joinedload(InvestmentHolding.investment_account),
                joinedload(InvestmentHolding.investment),
            )
            .filter(
                InvestmentHolding.user_id == user_id,
                InvestmentHolding.holding_type == "CURRENT",
            )
        )

        if account_id:
            query = query.filter(
                InvestmentHolding.investment_account_id == account_id
            )

        if investment_type:
            query = query.join(
                InvestmentMaster
            ).filter(InvestmentMaster.investment_type == investment_type)

        if search:
            search = f"%{search}%"
            query = query.join(
                InvestmentMaster
            ).filter(
                (InvestmentMaster.code.ilike(search))
                | (InvestmentMaster.name.ilike(search))
            )

        results = query.order_by(
            InvestmentHolding.updated_at.desc()
        ).all()
        counts = InvestmentHoldingService.payment_counts(
            db,
            [item.id for item in results],
        )

        return [
            InvestmentHoldingService.map_holding(item, counts.get(item.id, 0))
            for item in results
        ]

    @staticmethod
    def get_by_id(
        db: Session,
        holding_id,
        user_id,
    ):
        return (
            db.query(InvestmentHolding)
            .options(
                joinedload(InvestmentHolding.investment_account),
                joinedload(InvestmentHolding.investment),
            )
            .filter(
                InvestmentHolding.id == holding_id,
                InvestmentHolding.user_id == user_id,
            )
            .first()
        )

    @staticmethod
    def get_mapped(db: Session, holding_id, user_id):
        """One holding as listed (with its type details and payments count)."""
        holding = InvestmentHoldingService.get_by_id(db, holding_id, user_id)
        if holding is None:
            return None
        counts = InvestmentHoldingService.payment_counts(db, [holding.id])
        return InvestmentHoldingService.map_holding(holding, counts.get(holding.id, 0))

    # -----------------------------
    # Validation
    # -----------------------------
    @staticmethod
    def validate_references(db: Session, data, user_id):
        """The investment account is the user's, the investment one they see."""
        account = (
            db.query(InvestmentAccount)
            .filter(
                InvestmentAccount.id == data.investment_account_id,
                InvestmentAccount.user_id == user_id,
            )
            .first()
        )
        if not account:
            raise HTTPException(
                status_code=400,
                detail="Investment account not found.",
            )

        investment = InvestmentMasterService.get_by_id(
            db,
            data.investment_id,
            user_id,
        )
        if not investment:
            raise HTTPException(
                status_code=400,
                detail="Investment not found.",
            )
        return investment

    @staticmethod
    def amounts_of(investment: InvestmentMaster, data):
        """
        units / average_price / current_price to store, from what is
        entered for the valuation mode of the investment type.
        """
        info = type_info(investment.investment_type)
        prices = [data.units, data.average_price, data.current_price]
        amounts = [data.invested_amount, data.current_value]

        if info["valuation_mode"] == ValuationMode.VALUE:
            if any(x is not None for x in prices):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{info['label']} is entered as amounts - send invested_amount "
                        "and current_value, not units / prices."
                    ),
                )
            if any(x is None for x in amounts):
                raise HTTPException(
                    status_code=400,
                    detail=f"Invested amount and current value are required for {info['label']}.",
                )
            return value_position(data.invested_amount, data.current_value)

        if info["priced_by_market_data"]:
            return InvestmentHoldingService.market_data_amounts(info, data)

        if any(x is not None for x in amounts):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Invested amount and current value are calculated from units and "
                    f"prices for {info['label']} - send units, average_price and current_price."
                ),
            )
        if any(x is None for x in prices):
            raise HTTPException(
                status_code=400,
                detail="Units, average price and current price are required.",
            )
        if data.units <= 0:
            raise HTTPException(
                status_code=400,
                detail="Units must be greater than zero.",
            )
        return {
            "units": data.units,
            "average_price": data.average_price,
            "current_price": data.current_price,
        }

    @staticmethod
    def market_data_amounts(info: dict, data):
        """
        MF / STOCK: units and average cost - the price is the one of the
        investment master (a current_price sent is not stored).
        """
        if data.invested_amount is not None or data.current_value is not None:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"The value of a {info['label']} holding is units x the price of the "
                    "investment - send units and average_price."
                ),
            )
        if data.units is None or data.average_price is None:
            raise HTTPException(
                status_code=400,
                detail="Units and average price are required.",
            )
        if data.units <= 0:
            raise HTTPException(
                status_code=400,
                detail="Units must be greater than zero.",
            )
        return {
            "units": data.units,
            "average_price": data.average_price,
            "current_price": None,
        }

    @staticmethod
    def stored_amounts(investment: InvestmentMaster, amounts: dict) -> dict:
        """
        invested_amount / current_value / profit to store - MF / STOCK keep
        the invested amount only (their value comes from the master).
        """
        if type_info(investment.investment_type)["priced_by_market_data"]:
            return {
                "invested_amount": amounts["units"] * amounts["average_price"],
                "current_value": None,
                "profit_loss": None,
                "profit_percentage": None,
            }
        return InvestmentHoldingService.calculate(
            amounts["units"],
            amounts["average_price"],
            amounts["current_price"],
        )

    @staticmethod
    def check_duplicate(db: Session, data, user_id, holding_id=None):
        query = (
            db.query(InvestmentHolding)
            .filter(
                InvestmentHolding.user_id == user_id,
                InvestmentHolding.investment_account_id == data.investment_account_id,
                InvestmentHolding.investment_id == data.investment_id,
                InvestmentHolding.holding_type == "CURRENT",
            )
        )
        if holding_id:
            query = query.filter(InvestmentHolding.id != holding_id)

        if query.first():
            raise HTTPException(
                status_code=400,
                detail="Holding already exists.",
            )

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(
        db: Session,
        data: InvestmentHoldingCreate,
        user_id,
    ):
        investment = InvestmentHoldingService.validate_references(db, data, user_id)
        InvestmentHoldingService.check_duplicate(db, data, user_id)
        amounts = InvestmentHoldingService.amounts_of(investment, data)
        calculated = InvestmentHoldingService.stored_amounts(investment, amounts)

        holding = InvestmentHolding(
            investment_account_id=data.investment_account_id,
            investment_id=data.investment_id,
            holding_type=data.holding_type,
            remarks=data.remarks,
            **amounts,
            **calculated,
            user_id=user_id,
            last_updated=datetime.utcnow(),
        )

        db.add(holding)
        db.commit()
        return InvestmentHoldingService.get_mapped(db, holding.id, user_id)

    @staticmethod
    def update(
        db: Session,
        holding_id,
        data: InvestmentHoldingUpdate,
        user_id,
    ):
        holding = (
            InvestmentHoldingService.get_by_id(
                db,
                holding_id,
                user_id,
            )
        )
        if not holding:
            return None

        investment = InvestmentHoldingService.validate_references(db, data, user_id)
        InvestmentHoldingService.check_duplicate(db, data, user_id, holding_id)
        amounts = InvestmentHoldingService.amounts_of(investment, data)
        calculated = InvestmentHoldingService.stored_amounts(investment, amounts)

        holding.investment_account_id = data.investment_account_id
        holding.investment_id = data.investment_id
        holding.holding_type = data.holding_type
        holding.remarks = data.remarks
        for key, value in amounts.items():
            setattr(holding, key, value)

        holding.invested_amount = calculated["invested_amount"]
        holding.current_value = calculated["current_value"]
        holding.profit_loss = calculated["profit_loss"]
        holding.profit_percentage = calculated["profit_percentage"]
        holding.last_updated = datetime.utcnow()
        db.commit()
        return InvestmentHoldingService.get_mapped(db, holding.id, user_id)

    @staticmethod
    def delete(
        db: Session,
        holding_id,
        user_id,
    ):
        holding = (
            InvestmentHoldingService.get_by_id(
                db,
                holding_id,
                user_id,
            )
        )
        if not holding:
            return False

        # its manual payments go with it (ON DELETE CASCADE in the
        # database - removed here too, whatever the database does)
        db.query(InvestmentTransaction).filter(
            InvestmentTransaction.investment_holding_id == holding.id
        ).delete(synchronize_session=False)
        db.delete(holding)
        db.commit()
        return True
