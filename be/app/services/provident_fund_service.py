from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from app.constants.provident_fund import (
    PPF_MAX_YEARLY_DEPOSIT,
    PPF_MIN_YEARLY_DEPOSIT,
    EntryType,
    ProvidentFundStatus,
    SchemeType,
    WarningCode,
)
from app.models.investment_account import InvestmentAccount
from app.models.provident_fund import ProvidentFund
from app.schemas.provident_fund import (
    ProvidentFundCalculateRequest,
    ProvidentFundCreate,
    ProvidentFundStatusUpdate,
    ProvidentFundUpdate,
)
from app.services.provident_fund_rate_service import ProvidentFundRateService
from app.utils.provident_fund_calculator import (
    ZERO,
    financial_year_label,
    financial_year_of,
    format_inr,
    money,
    negative_balance_warning,
    ppf_deposits_allowed,
    ppf_maturity,
    ppf_warnings,
    ppf_year_deposits,
    project,
    rate_on,
    run_passbook,
    to_decimal,
)
STATUS_ORDER = {
    ProvidentFundStatus.ACTIVE: 0,
    ProvidentFundStatus.INACTIVE: 1,
    ProvidentFundStatus.CLOSED: 2,
}


class ProvidentFundService:
    """
    EPF / PPF accounts. The passbook (ProvidentFundEntry) is the only
    money stored - balance, interest, PPF maturity and deposit checks are
    derived on read (app/utils/provident_fund_calculator.py), so editing
    an entry or a rate is reflected everywhere immediately.
    """

    # -----------------------------
    # Derived values
    # -----------------------------
    @staticmethod
    def as_of(item: ProvidentFund, today: date) -> date:
        """Values of a closed account are as of its closing date."""
        if item.status == ProvidentFundStatus.CLOSED and item.closed_date:
            return min(item.closed_date, today)
        return today

    @staticmethod
    def ledger(item: ProvidentFund, rates, today: date, entries=None):
        return run_passbook(
            item.scheme_type,
            item.entries if entries is None else entries,
            rates,
            ProvidentFundService.as_of(item, today),
        )

    @staticmethod
    def build_warnings(item: ProvidentFund, entries, ledger: dict, as_of: date) -> list[dict]:
        warnings = negative_balance_warning(ledger["negative_balance"])
        if item.scheme_type == SchemeType.PPF:
            warnings = ppf_warnings(
                item.opening_date,
                item.extension_blocks,
                item.extension_with_contribution,
                entries,
                as_of,
            ) + warnings
        return warnings

    @staticmethod
    def map_provident_fund(item: ProvidentFund, rates, today: date | None = None):
        today = today or date.today()
        as_of = ProvidentFundService.as_of(item, today)
        entries = list(item.entries)
        ledger = ProvidentFundService.ledger(item, rates, today, entries)
        fy = financial_year_of(as_of)

        contributions = [x for x in entries if x.entry_type == EntryType.CONTRIBUTION]
        current_year_contributions = sum(
            (
                to_decimal(x.amount)
                for x in contributions
                if financial_year_of(x.entry_date) == fy
            ),
            ZERO,
        )
        account = item.investment_account

        result = {
            "id": item.id,
            "investment_account_id": item.investment_account_id,
            "scheme_type": item.scheme_type,
            "name": item.name,
            "account_number": item.account_number,
            "uan": item.uan,
            "institution_name": item.institution_name,
            "branch": item.branch,
            "opening_date": item.opening_date,
            "extension_blocks": item.extension_blocks or 0,
            "extension_with_contribution": bool(item.extension_with_contribution),
            "nominee": item.nominee,
            "status": item.status,
            "closed_date": item.closed_date,
            "closed_amount": item.closed_amount,
            "remarks": item.remarks,
            "user_id": item.user_id,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "account_name": account.name if account else "",
            "account_type": account.account_type if account else None,
            "provider_name": account.provider_name if account else None,
            "balance": ledger["balance"],
            "accrued_interest": ledger["accrued_interest"],
            "current_value": ledger["current_value"],
            "opening_balance": ledger["opening_balance"],
            "total_contributions": ledger["total_contributions"],
            "total_withdrawals": ledger["total_withdrawals"],
            "total_transfers_in": ledger["total_transfers_in"],
            "total_transfers_out": ledger["total_transfers_out"],
            "total_interest": ledger["total_interest"],
            "interest_earned": ledger["interest_earned"],
            "invested_amount": money(ledger["current_value"] - ledger["interest_earned"]),
            "employee_share": ledger["employee_share"],
            "employer_share": ledger["employer_share"],
            "vpf_share": ledger["vpf_share"],
            "pension_share": ledger["pension_share"],
            "current_financial_year": fy,
            "current_financial_year_label": financial_year_label(fy),
            "current_year_contributions": money(current_year_contributions),
            "current_interest_rate": rate_on(rates, as_of)[0],
            "rate_is_provisional": ledger["rate_is_provisional"],
            "entries_count": len(entries),
            "last_entry_date": max((x.entry_date for x in entries), default=None),
            "last_contribution_date": max((x.entry_date for x in contributions), default=None),
            "maturity_date": None,
            "original_maturity_date": None,
            "days_to_maturity": None,
            "is_matured": None,
            "is_maturing_soon": None,
            "deposits_allowed": None,
            "year_deposit_limit": None,
            "year_deposit_remaining": None,
            "year_minimum_met": None,
            "warnings": ProvidentFundService.build_warnings(item, entries, ledger, as_of),
        }

        if item.scheme_type == SchemeType.PPF:
            deposits = ppf_year_deposits(entries, fy)
            limit = Decimal(PPF_MAX_YEARLY_DEPOSIT)
            result.update(ppf_maturity(item.opening_date, item.extension_blocks, as_of))
            result.update({
                "deposits_allowed": (
                    item.status == ProvidentFundStatus.ACTIVE
                    and ppf_deposits_allowed(
                        item.opening_date,
                        item.extension_blocks,
                        item.extension_with_contribution,
                        as_of,
                    )
                ),
                "year_deposit_limit": money(limit),
                "year_deposit_remaining": money(max(limit - deposits, ZERO)),
                "year_minimum_met": deposits >= PPF_MIN_YEARLY_DEPOSIT,
            })
        return result

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def base_query(db: Session, user_id):
        return (
            db.query(ProvidentFund)
            .options(
                joinedload(ProvidentFund.investment_account),
                selectinload(ProvidentFund.entries),
            )
            .filter(ProvidentFund.user_id == user_id)
        )

    @staticmethod
    def apply_filters(query, scheme_type=None, status=None, account_id=None, search=None):
        if scheme_type:
            query = query.filter(ProvidentFund.scheme_type == scheme_type)
        if status:
            query = query.filter(ProvidentFund.status == status)
        if account_id:
            query = query.filter(ProvidentFund.investment_account_id == account_id)
        if search:
            search = f"%{search}%"
            query = query.filter(
                (ProvidentFund.name.ilike(search))
                | (ProvidentFund.account_number.ilike(search))
                | (ProvidentFund.uan.ilike(search))
                | (ProvidentFund.institution_name.ilike(search))
            )
        return query

    @staticmethod
    def sort_key(item: dict):
        return (
            STATUS_ORDER.get(item["status"], 9),
            item["scheme_type"],
            item["name"].lower(),
        )

    @staticmethod
    def get_all(
        db: Session,
        user_id,
        scheme_type=None,
        status=None,
        account_id=None,
        search=None,
        today: date | None = None,
    ):
        rates = ProvidentFundRateService.get_rate_map(db, user_id)
        query = ProvidentFundService.apply_filters(
            ProvidentFundService.base_query(db, user_id),
            scheme_type,
            status,
            account_id,
            search,
        )
        items = [
            ProvidentFundService.map_provident_fund(item, rates[item.scheme_type], today)
            for item in query.all()
        ]
        return sorted(items, key=ProvidentFundService.sort_key)

    @staticmethod
    def get_open(db: Session, user_id, today: date | None = None):
        """Active + inactive accounts - the ones counting in the net worth."""
        return [
            item
            for item in ProvidentFundService.get_all(db, user_id, today=today)
            if item["status"] in ProvidentFundStatus.OPEN
        ]

    @staticmethod
    def get_by_id(db: Session, fund_id, user_id):
        return (
            ProvidentFundService.base_query(db, user_id)
            .filter(ProvidentFund.id == fund_id)
            .first()
        )

    @staticmethod
    def get_mapped(db: Session, fund_id, user_id, today: date | None = None):
        item = ProvidentFundService.get_by_id(db, fund_id, user_id)
        if item is None:
            return None
        return ProvidentFundService.map_item(db, item, today)

    @staticmethod
    def map_item(db: Session, item: ProvidentFund, today: date | None = None):
        rates = ProvidentFundRateService.get_rates(db, item.user_id, item.scheme_type)
        return ProvidentFundService.map_provident_fund(item, rates, today)

    @staticmethod
    def get_summary(
        db: Session,
        user_id,
        scheme_type=None,
        account_id=None,
        today: date | None = None,
    ):
        today = today or date.today()
        fy = financial_year_of(today)
        items = ProvidentFundService.get_all(
            db,
            user_id,
            scheme_type=scheme_type,
            account_id=account_id,
            today=today,
        )
        open_items = [x for x in items if x["status"] in ProvidentFundStatus.OPEN]

        def total(rows, key):
            return money(sum((to_decimal(x[key]) for x in rows), ZERO))

        # the PPF limit is per person - deposits of every PPF account count
        ppf_items = [x for x in items if x["scheme_type"] == SchemeType.PPF]
        ppf_deposits = sum(
            (to_decimal(x["current_year_contributions"]) for x in ppf_items if x["current_financial_year"] == fy),
            ZERO,
        )

        return {
            "total_count": len(items),
            "active_count": len([x for x in items if x["status"] == ProvidentFundStatus.ACTIVE]),
            "inactive_count": len([x for x in items if x["status"] == ProvidentFundStatus.INACTIVE]),
            "closed_count": len([x for x in items if x["status"] == ProvidentFundStatus.CLOSED]),
            "epf_count": len([x for x in open_items if x["scheme_type"] == SchemeType.EPF]),
            "ppf_count": len([x for x in open_items if x["scheme_type"] == SchemeType.PPF]),
            "total_balance": total(open_items, "balance"),
            "total_accrued_interest": total(open_items, "accrued_interest"),
            "total_current_value": total(open_items, "current_value"),
            "epf_value": total([x for x in open_items if x["scheme_type"] == SchemeType.EPF], "current_value"),
            "ppf_value": total([x for x in open_items if x["scheme_type"] == SchemeType.PPF], "current_value"),
            "total_contributions": total(open_items, "total_contributions"),
            "total_interest_earned": total(open_items, "interest_earned"),
            "total_invested": total(open_items, "invested_amount"),
            "total_pension_share": total(open_items, "pension_share"),
            "current_financial_year": fy,
            "current_financial_year_label": financial_year_label(fy),
            "current_year_contributions": total(
                [x for x in open_items if x["current_financial_year"] == fy],
                "current_year_contributions",
            ),
            "ppf_current_year_deposits": money(ppf_deposits),
            "ppf_year_deposit_remaining": money(max(Decimal(PPF_MAX_YEARLY_DEPOSIT) - ppf_deposits, ZERO)),
            "ppf_maturing_soon_count": len([x for x in open_items if x["is_maturing_soon"]]),
            "warnings_count": sum(len(x["warnings"]) for x in open_items),
        }

    @staticmethod
    def get_statement(
        db: Session,
        fund_id,
        user_id,
        financial_year: int | None = None,
        today: date | None = None,
    ):
        """Year-wise passbook: opening, contributions, interest, closing - with the months."""
        today = today or date.today()
        item = ProvidentFundService.get_by_id(db, fund_id, user_id)
        if item is None:
            return None

        rates = ProvidentFundRateService.get_rates(db, user_id, item.scheme_type)
        ledger = ProvidentFundService.ledger(item, rates, today)
        years = ledger["years"]
        if financial_year is not None:
            years = [x for x in years if x["financial_year"] == financial_year]

        if item.scheme_type == SchemeType.PPF:
            years = [
                {
                    **year,
                    "deposit_limit_exceeded": year["contributions"] > PPF_MAX_YEARLY_DEPOSIT,
                    "minimum_met": year["contributions"] >= PPF_MIN_YEARLY_DEPOSIT,
                }
                for year in years
            ]

        return {
            "provident_fund": ProvidentFundService.map_provident_fund(item, rates, today),
            "years": years,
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
    def check_duplicates(db: Session, data, user_id, fund_id=None):
        query = db.query(ProvidentFund).filter(
            ProvidentFund.user_id == user_id,
            func.lower(ProvidentFund.name) == data.name.lower(),
        )
        if fund_id:
            query = query.filter(ProvidentFund.id != fund_id)
        if query.first():
            raise HTTPException(
                status_code=400,
                detail=f"Provident fund {data.name} already exists.",
            )

        if data.account_number:
            query = db.query(ProvidentFund).filter(
                ProvidentFund.user_id == user_id,
                ProvidentFund.scheme_type == data.scheme_type,
                func.lower(ProvidentFund.account_number) == data.account_number.lower(),
            )
            if fund_id:
                query = query.filter(ProvidentFund.id != fund_id)
            if query.first():
                label = "Member id" if data.scheme_type == SchemeType.EPF else "Account number"
                raise HTTPException(
                    status_code=400,
                    detail=f"{label} {data.account_number} already exists.",
                )

    @staticmethod
    def validate_against_entries(item: ProvidentFund, data: ProvidentFundUpdate):
        """Changes the passbook could no longer follow."""
        entries = list(item.entries)
        if entries and data.scheme_type != item.scheme_type:
            raise HTTPException(
                status_code=400,
                detail="The scheme cannot be changed once entries are recorded.",
            )

        first = min((x.entry_date for x in entries), default=None)
        if first is not None and data.opening_date > first:
            raise HTTPException(
                status_code=400,
                detail=f"There are entries from {first.isoformat()} - the opening date cannot be after them.",
            )

        if item.closed_date is not None and data.opening_date > item.closed_date:
            raise HTTPException(
                status_code=400,
                detail="The opening date cannot be after the closing date.",
            )

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(db: Session, data: ProvidentFundCreate, user_id, today: date | None = None):
        today = today or date.today()
        account = ProvidentFundService.validate_account(db, data.investment_account_id, user_id)
        if data.opening_date > today:
            raise HTTPException(
                status_code=400,
                detail="Opening date cannot be in the future.",
            )
        ProvidentFundService.check_duplicates(db, data, user_id)

        payload = data.model_dump()
        if not payload.get("institution_name"):
            payload["institution_name"] = account.provider_name

        item = ProvidentFund(
            **payload,
            status=ProvidentFundStatus.ACTIVE,
            user_id=user_id,
        )
        db.add(item)
        db.commit()
        return ProvidentFundService.get_mapped(db, item.id, user_id, today)

    @staticmethod
    def update(db: Session, fund_id, data: ProvidentFundUpdate, user_id, today: date | None = None):
        today = today or date.today()
        item = ProvidentFundService.get_by_id(db, fund_id, user_id)
        if item is None:
            return None

        ProvidentFundService.validate_account(db, data.investment_account_id, user_id)
        if data.opening_date > today:
            raise HTTPException(
                status_code=400,
                detail="Opening date cannot be in the future.",
            )
        ProvidentFundService.check_duplicates(db, data, user_id, fund_id)
        ProvidentFundService.validate_against_entries(item, data)

        for key, value in data.model_dump().items():
            setattr(item, key, value)

        db.commit()
        db.expire_all()
        return ProvidentFundService.get_mapped(db, fund_id, user_id, today)

    @staticmethod
    def update_status(
        db: Session,
        fund_id,
        data: ProvidentFundStatusUpdate,
        user_id,
        today: date | None = None,
    ):
        today = today or date.today()
        item = ProvidentFundService.get_by_id(db, fund_id, user_id)
        if item is None:
            return None

        if data.status != ProvidentFundStatus.CLOSED:
            item.closed_date = None
            item.closed_amount = None
        else:
            closed_date = data.closed_date or today
            if closed_date > today:
                raise HTTPException(status_code=400, detail="Closing date cannot be in the future.")
            if closed_date < item.opening_date:
                raise HTTPException(status_code=400, detail="Closing date cannot be before the opening date.")
            last = max((x.entry_date for x in item.entries), default=None)
            if last is not None and closed_date < last:
                raise HTTPException(
                    status_code=400,
                    detail=f"There are entries up to {last.isoformat()} - the closing date cannot be before them.",
                )

            if data.closed_amount is not None:
                closed_amount = data.closed_amount
            else:
                # value on the closing date
                rates = ProvidentFundRateService.get_rates(db, user_id, item.scheme_type)
                closed_amount = run_passbook(item.scheme_type, item.entries, rates, closed_date)["current_value"]
            item.closed_date = closed_date
            item.closed_amount = money(max(closed_amount, ZERO))

        item.status = data.status
        if data.remarks is not None:
            item.remarks = data.remarks

        db.commit()
        db.expire_all()
        return ProvidentFundService.get_mapped(db, fund_id, user_id, today)

    @staticmethod
    def delete(db: Session, fund_id, user_id):
        item = ProvidentFundService.get_by_id(db, fund_id, user_id)
        if item is None:
            return False
        # entries go with it; linked bank transactions are kept
        db.delete(item)
        db.commit()
        return True

    # -----------------------------
    # Calculator (nothing saved)
    # -----------------------------
    @staticmethod
    def calculate(db: Session, data: ProvidentFundCalculateRequest, user_id, today: date | None = None):
        today = today or date.today()
        start_fy = data.start_financial_year or financial_year_of(today)
        rate = data.interest_rate
        if rate is None:
            rates = ProvidentFundRateService.get_rates(db, user_id, data.scheme_type)
            rate = rate_on(rates, today)[0]

        result = project(
            data.scheme_type,
            start_fy,
            data.years,
            rate,
            data.contribution_amount,
            data.contribution_frequency,
            data.opening_balance,
            data.annual_increase_percentage,
        )

        warnings = []
        if data.scheme_type == SchemeType.PPF:
            limit = Decimal(PPF_MAX_YEARLY_DEPOSIT)
            for row in result["years"]:
                if row["contributions"] > limit:
                    warnings.append({
                        "code": WarningCode.PPF_LIMIT_EXCEEDED,
                        "financial_year": row["financial_year"],
                        "entry_date": None,
                        "amount": money(row["contributions"] - limit),
                        "message": (
                            f"{row['label']}: deposits of {format_inr(row['contributions'])} are above "
                            f"the {format_inr(limit)} yearly limit - the excess earns no interest."
                        ),
                    })

        return {
            "scheme_type": data.scheme_type,
            "interest_rate": to_decimal(rate),
            "contribution_frequency": data.contribution_frequency,
            **result,
            "warnings": warnings,
        }
