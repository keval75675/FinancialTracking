from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.constants.provident_fund import RateSource, SchemeType
from app.models.provident_fund import ProvidentFundInterestRate
from app.schemas.provident_fund import (
    ProvidentFundRateCreate,
    ProvidentFundRateUpdate,
)
from app.utils.provident_fund_calculator import merge_rates


class ProvidentFundRateService:
    """
    Interest rates of EPF / PPF. Official rates (user_id empty) are seeded
    by database/provident_fund.sql and cannot be changed from the API. A
    user adds their own rate for a date to correct / complete them - it
    replaces the official rate of that date for that user only.
    """

    # -----------------------------
    # Rates used by the calculations
    # -----------------------------
    @staticmethod
    def get_rates(db: Session, user_id, scheme_type: str) -> list[dict]:
        """Official + own rates of a scheme, own first on the same date, oldest first."""
        rows = (
            db.query(ProvidentFundInterestRate)
            .filter(
                ProvidentFundInterestRate.scheme_type == scheme_type,
                (ProvidentFundInterestRate.user_id.is_(None))
                | (ProvidentFundInterestRate.user_id == user_id),
            )
            .all()
        )
        return merge_rates(
            [x for x in rows if x.user_id is None],
            [x for x in rows if x.user_id is not None],
        )

    @staticmethod
    def get_rate_map(db: Session, user_id) -> dict:
        """{scheme type: rates}"""
        return {
            scheme: ProvidentFundRateService.get_rates(db, user_id, scheme)
            for scheme in SchemeType.ALL
        }

    # -----------------------------
    # Mapping
    # -----------------------------
    @staticmethod
    def map_rate(row: dict) -> dict:
        return {
            "id": row["id"],
            "scheme_type": row["scheme_type"],
            "effective_from": row["effective_from"],
            "interest_rate": row["interest_rate"],
            "remarks": row["remarks"],
            "source": row["source"],
            "official_rate": row["official_rate"],
            "is_editable": row["source"] == RateSource.USER,
        }

    @staticmethod
    def get_all(db: Session, user_id, scheme_type: str | None = None):
        """Rates in force for the user (own ones replacing official ones), newest first per scheme."""
        schemes = [scheme_type] if scheme_type else SchemeType.ALL
        result = []
        for scheme in schemes:
            rows = ProvidentFundRateService.get_rates(db, user_id, scheme)
            result.extend(
                ProvidentFundRateService.map_rate(row)
                for row in reversed(rows)
            )
        return result

    # -----------------------------
    # Own rates
    # -----------------------------
    @staticmethod
    def get_own(db: Session, rate_id, user_id):
        """Own rate of the user. Official rates -> 400, unknown -> None."""
        rate = (
            db.query(ProvidentFundInterestRate)
            .filter(ProvidentFundInterestRate.id == rate_id)
            .first()
        )
        if rate is None or (rate.user_id is not None and rate.user_id != user_id):
            return None
        if rate.user_id is None:
            raise HTTPException(
                status_code=400,
                detail="Official rates cannot be changed. Add your own rate for the same date instead.",
            )
        return rate

    @staticmethod
    def check_duplicate(db: Session, data, user_id, rate_id=None):
        query = db.query(ProvidentFundInterestRate).filter(
            ProvidentFundInterestRate.user_id == user_id,
            ProvidentFundInterestRate.scheme_type == data.scheme_type,
            ProvidentFundInterestRate.effective_from == data.effective_from,
        )
        if rate_id:
            query = query.filter(ProvidentFundInterestRate.id != rate_id)
        if query.first():
            raise HTTPException(
                status_code=400,
                detail=(
                    f"You already have a {data.scheme_type} rate from "
                    f"{data.effective_from.isoformat()}. Edit it instead."
                ),
            )

    @staticmethod
    def find_mapped(db: Session, user_id, rate_id):
        return next(
            (
                x for x in ProvidentFundRateService.get_all(db, user_id)
                if x["id"] == rate_id
            ),
            None,
        )

    @staticmethod
    def create(db: Session, data: ProvidentFundRateCreate, user_id):
        ProvidentFundRateService.check_duplicate(db, data, user_id)
        rate = ProvidentFundInterestRate(
            **data.model_dump(),
            user_id=user_id,
        )
        db.add(rate)
        db.commit()
        db.refresh(rate)
        return ProvidentFundRateService.find_mapped(db, user_id, rate.id)

    @staticmethod
    def update(db: Session, rate_id, data: ProvidentFundRateUpdate, user_id):
        rate = ProvidentFundRateService.get_own(db, rate_id, user_id)
        if rate is None:
            return None
        ProvidentFundRateService.check_duplicate(db, data, user_id, rate_id)
        for key, value in data.model_dump().items():
            setattr(rate, key, value)
        db.commit()
        return ProvidentFundRateService.find_mapped(db, user_id, rate.id)

    @staticmethod
    def delete(db: Session, rate_id, user_id):
        rate = ProvidentFundRateService.get_own(db, rate_id, user_id)
        if rate is None:
            return False
        db.delete(rate)
        db.commit()
        return True
