from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.investment_account import InvestmentAccount
from app.models.provident_fund import ProvidentFund
from app.schemas.investment_account import (
    InvestmentAccountCreate,
    InvestmentAccountUpdate,
)


class InvestmentAccountService:

    @staticmethod
    def get_all(db: Session, user_id):
        return (
            db.query(InvestmentAccount)
            .filter(InvestmentAccount.user_id == user_id)
            .order_by(InvestmentAccount.name)
            .all()
        )

    @staticmethod
    def get_by_id(db: Session, account_id, user_id):
        return (
            db.query(InvestmentAccount)
            .filter(
                InvestmentAccount.id == account_id,
                InvestmentAccount.user_id == user_id,
            )
            .first()
        )

    @staticmethod
    def create(
        db: Session,
        data: InvestmentAccountCreate,
        user_id,
    ):
        account = InvestmentAccount(
            **data.model_dump(),
            user_id=user_id,
        )

        db.add(account)
        db.commit()
        db.refresh(account)

        return account

    @staticmethod
    def update(
        db: Session,
        account_id,
        data: InvestmentAccountUpdate,
        user_id,
    ):
        account = InvestmentAccountService.get_by_id(
            db,
            account_id,
            user_id,
        )

        if not account:
            return None

        for key, value in data.model_dump().items():
            setattr(account, key, value)

        db.commit()
        db.refresh(account)

        return account

    @staticmethod
    def delete(
        db: Session,
        account_id,
        user_id,
    ):
        account = InvestmentAccountService.get_by_id(
            db,
            account_id,
            user_id,
        )

        if not account:
            return False

        # EPF / PPF accounts keep their investment account (no cascade)
        funds = (
            db.query(ProvidentFund)
            .filter(ProvidentFund.investment_account_id == account_id)
            .count()
        )
        if funds:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Investment account is used by {funds} provident fund"
                    f"{'s' if funds > 1 else ''}. Move or delete them first."
                ),
            )

        db.delete(account)
        db.commit()

        return True