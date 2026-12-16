from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.constants.fixed_deposit import (
    FixedDepositStatus,
    MATURING_SOON_DAYS,
)
from app.models.fixed_deposit import FixedDeposit
from app.models.investment_account import InvestmentAccount
from app.schemas.fixed_deposit import (
    FixedDepositCalculateRequest,
    FixedDepositCreate,
    FixedDepositStatusUpdate,
    FixedDepositUpdate,
)
from app.utils.fd_calculator import (
    calculate_current_value,
    calculate_maturity,
    calculate_maturity_date,
    calculate_progress,
    money,
)


class FixedDepositService:

    # -----------------------------
    # Mapping / derived values
    # -----------------------------
    @staticmethod
    def derive_maturity(item: FixedDeposit):
        """
        Maturity date / amount / interest / payout are never stored -
        they are always derived from the booking details.
        """
        maturity_date = calculate_maturity_date(
            item.start_date,
            item.tenure_months,
            item.tenure_days,
        )
        maturity = calculate_maturity(
            item.principal_amount,
            item.interest_rate,
            item.tenure_months,
            item.tenure_days,
            item.compounding_frequency,
            item.interest_payout,
        )
        return {
            "maturity_date": maturity_date,
            **maturity,
        }

    @staticmethod
    def map_fixed_deposit(item: FixedDeposit, as_of: date | None = None):
        as_of = as_of or date.today()

        derived = FixedDepositService.derive_maturity(item)
        maturity_date = derived["maturity_date"]
        maturity_amount = derived["maturity_amount"]

        progress = calculate_progress(
            item.start_date,
            maturity_date,
            as_of,
        )

        is_open = item.status == FixedDepositStatus.ACTIVE

        if is_open:
            current_value = calculate_current_value(
                item.principal_amount,
                item.interest_rate,
                item.start_date,
                maturity_date,
                item.compounding_frequency,
                item.interest_payout,
                as_of,
                maturity_amount,
            )
        elif item.closed_amount is not None:
            current_value = money(item.closed_amount)
        else:
            current_value = maturity_amount

        days_remaining = progress["days_remaining"]

        return {
            "id": item.id,
            "investment_account_id": item.investment_account_id,
            "name": item.name,
            "bank_name": item.bank_name,
            "branch": item.branch,
            "fd_number": item.fd_number,
            "principal_amount": item.principal_amount,
            "interest_rate": item.interest_rate,
            "tenure_months": item.tenure_months,
            "tenure_days": item.tenure_days,
            "compounding_frequency": item.compounding_frequency,
            "interest_payout": item.interest_payout,
            "start_date": item.start_date,
            "auto_renew": item.auto_renew,
            "nominee": item.nominee,
            "status": item.status,
            "closed_date": item.closed_date,
            "closed_amount": item.closed_amount,
            "remarks": item.remarks,
            "user_id": item.user_id,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "account_name": item.investment_account.name,
            "account_type": item.investment_account.account_type,
            "provider_name": item.investment_account.provider_name,
            "maturity_date": maturity_date,
            "maturity_amount": maturity_amount,
            "total_interest": derived["total_interest"],
            "periodic_payout": derived["periodic_payout"],
            "current_value": current_value,
            "total_days": progress["total_days"],
            "days_elapsed": progress["days_elapsed"],
            "days_remaining": days_remaining,
            "progress_percentage": progress["progress_percentage"],
            "is_overdue": is_open and days_remaining < 0,
            "is_maturing_soon": is_open and 0 <= days_remaining <= MATURING_SOON_DAYS,
        }

    @staticmethod
    def calculate(data: FixedDepositCalculateRequest):
        maturity_date = calculate_maturity_date(
            data.start_date,
            data.tenure_months,
            data.tenure_days,
        )
        result = calculate_maturity(
            data.principal_amount,
            data.interest_rate,
            data.tenure_months,
            data.tenure_days,
            data.compounding_frequency,
            data.interest_payout,
        )
        return {
            "maturity_date": maturity_date,
            "total_days": (maturity_date - data.start_date).days,
            **result,
        }

    # -----------------------------
    # Validation helpers
    # -----------------------------
    @staticmethod
    def validate_account(db: Session, account_id, user_id):
        account = (
            db.query(InvestmentAccount)
            .filter(
                InvestmentAccount.id == account_id,
                InvestmentAccount.user_id == user_id,
            )
            .first()
        )
        if not account:
            raise HTTPException(
                status_code=400,
                detail="Investment account not found.",
            )
        return account

    @staticmethod
    def is_duplicate(
        db: Session,
        user_id,
        account_id,
        fd_number,
        fd_id=None,
    ):
        if not fd_number:
            return None

        query = db.query(FixedDeposit).filter(
            FixedDeposit.user_id == user_id,
            FixedDeposit.investment_account_id == account_id,
            FixedDeposit.fd_number.ilike(fd_number),
        )

        if fd_id:
            query = query.filter(FixedDeposit.id != fd_id)

        return query.first()

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def base_query(db: Session, user_id):
        return (
            db.query(FixedDeposit)
            .options(joinedload(FixedDeposit.investment_account))
            .filter(FixedDeposit.user_id == user_id)
        )

    @staticmethod
    def apply_filters(query, account_id=None, status=None, search=None):
        if account_id:
            query = query.filter(
                FixedDeposit.investment_account_id == account_id
            )

        if status:
            query = query.filter(FixedDeposit.status == status)

        if search:
            search = f"%{search}%"
            query = query.filter(
                (FixedDeposit.name.ilike(search))
                | (FixedDeposit.fd_number.ilike(search))
                | (FixedDeposit.bank_name.ilike(search))
            )

        return query

    @staticmethod
    def get_all(
        db: Session,
        user_id,
        account_id=None,
        status=None,
        search=None,
    ):
        query = FixedDepositService.apply_filters(
            FixedDepositService.base_query(db, user_id),
            account_id,
            status,
            search,
        )

        results = [
            FixedDepositService.map_fixed_deposit(item)
            for item in query.all()
        ]

        # maturity_date is derived, so ordering happens here
        return sorted(
            results,
            key=lambda x: (x["maturity_date"], x["name"].lower()),
        )

    @staticmethod
    def get_by_id(db: Session, fd_id, user_id):
        return (
            FixedDepositService.base_query(db, user_id)
            .filter(FixedDeposit.id == fd_id)
            .first()
        )

    @staticmethod
    def get_summary(
        db: Session,
        user_id,
        account_id=None,
    ):
        query = FixedDepositService.apply_filters(
            FixedDepositService.base_query(db, user_id),
            account_id,
        )
        items = [
            FixedDepositService.map_fixed_deposit(item)
            for item in query.all()
        ]

        active = [x for x in items if x["status"] == FixedDepositStatus.ACTIVE]

        total_principal = sum(
            (Decimal(x["principal_amount"]) for x in active),
            Decimal(0),
        )
        weighted_rate = sum(
            (Decimal(x["principal_amount"]) * Decimal(x["interest_rate"]) for x in active),
            Decimal(0),
        )

        return {
            "total_deposits": len(items),
            "active_count": len(active),
            "matured_count": len(
                [x for x in items if x["status"] == FixedDepositStatus.MATURED]
            ),
            "closed_count": len(
                [x for x in items if x["status"] == FixedDepositStatus.CLOSED]
            ),
            "renewed_count": len(
                [x for x in items if x["status"] == FixedDepositStatus.RENEWED]
            ),
            "maturing_soon_count": len(
                [x for x in active if x["is_maturing_soon"]]
            ),
            "overdue_count": len(
                [x for x in active if x["is_overdue"]]
            ),
            "total_principal": money(total_principal),
            "total_maturity_amount": money(
                sum((Decimal(x["maturity_amount"]) for x in active), Decimal(0))
            ),
            "total_interest": money(
                sum((Decimal(x["total_interest"]) for x in active), Decimal(0))
            ),
            "total_current_value": money(
                sum((Decimal(x["current_value"]) for x in active), Decimal(0))
            ),
            "average_interest_rate": money(
                weighted_rate / total_principal if total_principal > 0 else Decimal(0)
            ),
        }

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(
        db: Session,
        data: FixedDepositCreate,
        user_id,
    ):
        account = FixedDepositService.validate_account(
            db,
            data.investment_account_id,
            user_id,
        )

        if FixedDepositService.is_duplicate(
            db,
            user_id,
            data.investment_account_id,
            data.fd_number,
        ):
            raise HTTPException(
                status_code=400,
                detail=f"FD number {data.fd_number} already exists for this account.",
            )

        payload = data.model_dump()

        if not payload.get("bank_name"):
            payload["bank_name"] = account.provider_name

        fd = FixedDeposit(
            **payload,
            status=FixedDepositStatus.ACTIVE,
            user_id=user_id,
        )

        db.add(fd)
        db.commit()
        db.refresh(fd)
        return FixedDepositService.map_fixed_deposit(fd)

    @staticmethod
    def update(
        db: Session,
        fd_id,
        data: FixedDepositUpdate,
        user_id,
    ):
        fd = FixedDepositService.get_by_id(db, fd_id, user_id)
        if not fd:
            return None

        FixedDepositService.validate_account(
            db,
            data.investment_account_id,
            user_id,
        )

        if FixedDepositService.is_duplicate(
            db,
            user_id,
            data.investment_account_id,
            data.fd_number,
            fd_id,
        ):
            raise HTTPException(
                status_code=400,
                detail=f"FD number {data.fd_number} already exists for this account.",
            )

        for key, value in data.model_dump().items():
            setattr(fd, key, value)

        db.commit()
        db.refresh(fd)
        return FixedDepositService.map_fixed_deposit(fd)

    @staticmethod
    def update_status(
        db: Session,
        fd_id,
        data: FixedDepositStatusUpdate,
        user_id,
    ):
        fd = FixedDepositService.get_by_id(db, fd_id, user_id)
        if not fd:
            return None

        fd.status = data.status

        if data.status == FixedDepositStatus.ACTIVE:
            fd.closed_date = None
            fd.closed_amount = None
        else:
            fd.closed_date = data.closed_date or date.today()
            if data.closed_amount is not None:
                fd.closed_amount = money(data.closed_amount)
            elif data.status == FixedDepositStatus.MATURED:
                # default to the calculated maturity amount
                fd.closed_amount = FixedDepositService.derive_maturity(fd)["maturity_amount"]

        if data.remarks is not None:
            fd.remarks = data.remarks

        db.commit()
        db.refresh(fd)
        return FixedDepositService.map_fixed_deposit(fd)

    @staticmethod
    def delete(db: Session, fd_id, user_id):
        fd = FixedDepositService.get_by_id(db, fd_id, user_id)
        if not fd:
            return False

        db.delete(fd)
        db.commit()
        return True
