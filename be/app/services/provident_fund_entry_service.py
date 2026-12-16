from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.constants.provident_fund import (
    EntryType,
    ProvidentFundStatus,
    SchemeType,
)
from app.models.liability import LiabilityPayment
from app.models.models import Transaction
from app.models.provident_fund import ProvidentFund, ProvidentFundEntry
from app.schemas.provident_fund import (
    ProvidentFundEntryCreate,
    ProvidentFundEntryUpdate,
    ProvidentFundInterestUpdate,
)
from app.services.provident_fund_rate_service import ProvidentFundRateService
from app.services.provident_fund_service import ProvidentFundService
from app.utils.provident_fund_calculator import (
    financial_year_end,
    financial_year_label,
    financial_year_of,
    financial_year_start,
    ordered_entries,
)

EPF_ONLY_FIELDS = ("employee_share", "employer_share", "vpf_share", "pension_share", "wage_month")


class ProvidentFundEntryService:
    """
    Passbook entries of an EPF / PPF account - entered by hand. Every
    response carries the balance after the entry and the warnings of its
    year (PPF yearly limit / minimum, deposit after maturity, withdrawals
    above the balance). Warnings never block a save.
    """

    # -----------------------------
    # Mapping
    # -----------------------------
    @staticmethod
    def map_entry(entry: ProvidentFundEntry, balances: dict, warnings: list | None = None):
        txn = entry.transaction
        fy = financial_year_of(entry.entry_date)
        return {
            "id": entry.id,
            "provident_fund_id": entry.provident_fund_id,
            "entry_date": entry.entry_date,
            "entry_type": entry.entry_type,
            "amount": entry.amount,
            "employee_share": entry.employee_share,
            "employer_share": entry.employer_share,
            "vpf_share": entry.vpf_share,
            "pension_share": entry.pension_share,
            "wage_month": entry.wage_month,
            "interest_fy": entry.interest_fy,
            "interest_fy_label": financial_year_label(entry.interest_fy) if entry.interest_fy is not None else None,
            "transaction_id": entry.transaction_id,
            "remarks": entry.remarks,
            "user_id": entry.user_id,
            "created_at": entry.created_at,
            "updated_at": entry.updated_at,
            "financial_year": fy,
            "financial_year_label": financial_year_label(fy),
            "balance_after": balances.get(entry.id),
            "transaction_date": txn.txn_date if txn else None,
            "transaction_description": txn.description if txn else None,
            "transaction_amount": txn.amount if txn else None,
            "account_name": txn.account.name if txn and txn.account else None,
            "warnings": warnings or [],
        }

    @staticmethod
    def entry_warnings(warnings: list[dict], entry: ProvidentFundEntry) -> list[dict]:
        """Warnings of the account about the year (or date) of the entry."""
        fy = entry.interest_fy if entry.entry_type == EntryType.INTEREST else financial_year_of(entry.entry_date)
        return [
            x for x in warnings
            if x["financial_year"] == fy or x["entry_date"] == entry.entry_date
        ]

    # -----------------------------
    # Queries
    # -----------------------------
    @staticmethod
    def load_entries(db: Session, fund: ProvidentFund):
        entries = (
            db.query(ProvidentFundEntry)
            .options(joinedload(ProvidentFundEntry.transaction).joinedload(Transaction.account))
            .filter(ProvidentFundEntry.provident_fund_id == fund.id)
            .order_by(ProvidentFundEntry.created_at, ProvidentFundEntry.id)
            .all()
        )
        return ordered_entries(entries)

    @staticmethod
    def get_all(db: Session, fund: ProvidentFund, today: date | None = None):
        """Passbook order (oldest first) with the balance after every entry."""
        today = today or date.today()
        entries = ProvidentFundEntryService.load_entries(db, fund)
        rates = ProvidentFundRateService.get_rates(db, fund.user_id, fund.scheme_type)
        ledger = ProvidentFundService.ledger(fund, rates, today, entries)
        return [
            ProvidentFundEntryService.map_entry(entry, ledger["balances"])
            for entry in entries
        ]

    @staticmethod
    def get_mapped(db: Session, fund: ProvidentFund, entry_id, today: date | None = None):
        """One entry with its balance and the warnings of its year."""
        today = today or date.today()
        db.expire_all()
        fund = db.query(ProvidentFund).filter(ProvidentFund.id == fund.id).first()
        entries = ProvidentFundEntryService.load_entries(db, fund)
        rates = ProvidentFundRateService.get_rates(db, fund.user_id, fund.scheme_type)
        ledger = ProvidentFundService.ledger(fund, rates, today, entries)
        warnings = ProvidentFundService.build_warnings(
            fund,
            entries,
            ledger,
            ProvidentFundService.as_of(fund, today),
        )
        entry = next((x for x in entries if x.id == entry_id), None)
        if entry is None:
            return None
        return ProvidentFundEntryService.map_entry(
            entry,
            ledger["balances"],
            ProvidentFundEntryService.entry_warnings(warnings, entry),
        )

    @staticmethod
    def get_by_id(db: Session, fund: ProvidentFund, entry_id):
        return (
            db.query(ProvidentFundEntry)
            .filter(
                ProvidentFundEntry.id == entry_id,
                ProvidentFundEntry.provident_fund_id == fund.id,
            )
            .first()
        )

    # -----------------------------
    # Validation
    # -----------------------------
    @staticmethod
    def ensure_open(fund: ProvidentFund):
        if fund.status == ProvidentFundStatus.CLOSED:
            raise HTTPException(
                status_code=400,
                detail="Provident fund is closed. Reopen it to change its entries.",
            )

    @staticmethod
    def validate_transaction(db: Session, fund: ProvidentFund, data, user_id, entry_id=None):
        direction = EntryType.LINKABLE.get(data.entry_type)
        if direction is None:
            raise HTTPException(
                status_code=400,
                detail="Only contributions and withdrawals can be linked to a bank transaction.",
            )
        if fund.scheme_type == SchemeType.EPF and data.entry_type == EntryType.CONTRIBUTION:
            raise HTTPException(
                status_code=400,
                detail="EPF contributions are deducted from the salary - there is no bank transaction to link.",
            )

        txn = (
            db.query(Transaction)
            .filter(
                Transaction.id == data.transaction_id,
                Transaction.user_id == user_id,
            )
            .first()
        )
        if not txn:
            raise HTTPException(status_code=400, detail="Transaction not found.")

        amount = Decimal(str(txn.amount or 0))
        if direction == "OUT" and amount >= 0:
            raise HTTPException(
                status_code=400,
                detail="A deposit can only be linked to a money out transaction.",
            )
        if direction == "IN" and amount <= 0:
            raise HTTPException(
                status_code=400,
                detail="A withdrawal can only be linked to a money in transaction.",
            )

        query = db.query(ProvidentFundEntry).filter(ProvidentFundEntry.transaction_id == data.transaction_id)
        if entry_id:
            query = query.filter(ProvidentFundEntry.id != entry_id)
        if query.first():
            raise HTTPException(
                status_code=400,
                detail="Transaction is already linked to another provident fund entry.",
            )
        if db.query(LiabilityPayment).filter(LiabilityPayment.transaction_id == data.transaction_id).first():
            raise HTTPException(
                status_code=400,
                detail="Transaction is already linked to a liability payment.",
            )

    @staticmethod
    def validate(
        db: Session,
        fund: ProvidentFund,
        data,
        user_id,
        entry: ProvidentFundEntry | None = None,
        today: date | None = None,
    ):
        today = today or date.today()
        ProvidentFundEntryService.ensure_open(fund)

        if data.entry_date < fund.opening_date:
            raise HTTPException(
                status_code=400,
                detail=f"Entry date must be on or after the opening date ({fund.opening_date.isoformat()}).",
            )
        if data.entry_date > today:
            raise HTTPException(status_code=400, detail="Entry date cannot be in the future.")

        if fund.scheme_type != SchemeType.EPF:
            used = [key for key in EPF_ONLY_FIELDS if getattr(data, key) is not None]
            if used:
                raise HTTPException(
                    status_code=400,
                    detail=f"{', '.join(used)}: for EPF accounts only.",
                )

        others = [x for x in fund.entries if entry is None or x.id != entry.id]
        opening = next((x for x in others if x.entry_type == EntryType.OPENING_BALANCE), None)

        if data.entry_type == EntryType.OPENING_BALANCE:
            if opening is not None:
                raise HTTPException(
                    status_code=400,
                    detail="The opening balance is already recorded. Edit it instead.",
                )
            earlier = min((x.entry_date for x in others), default=None)
            if earlier is not None and earlier < data.entry_date:
                raise HTTPException(
                    status_code=400,
                    detail=f"There are entries from {earlier.isoformat()} - the opening balance must be the first entry.",
                )
        elif opening is not None and data.entry_date < opening.entry_date:
            raise HTTPException(
                status_code=400,
                detail=f"Entry date must be on or after the opening balance ({opening.entry_date.isoformat()}).",
            )

        if data.entry_type == EntryType.INTEREST:
            fy = data.interest_fy
            if fy < financial_year_of(fund.opening_date):
                raise HTTPException(
                    status_code=400,
                    detail=f"{financial_year_label(fy)} is before the account was opened.",
                )
            if fy > financial_year_of(today):
                raise HTTPException(
                    status_code=400,
                    detail=f"{financial_year_label(fy)} has not started yet.",
                )
            if data.entry_date < financial_year_start(fy):
                raise HTTPException(
                    status_code=400,
                    detail=f"Interest of {financial_year_label(fy)} cannot be credited before the year starts.",
                )
            if any(x.entry_type == EntryType.INTEREST and x.interest_fy == fy for x in others):
                raise HTTPException(
                    status_code=400,
                    detail=f"Interest of {financial_year_label(fy)} is already recorded. Edit it instead.",
                )

        if data.transaction_id is not None:
            ProvidentFundEntryService.validate_transaction(
                db,
                fund,
                data,
                user_id,
                entry.id if entry else None,
            )

    # -----------------------------
    # Create / Update / Delete
    # -----------------------------
    @staticmethod
    def create(
        db: Session,
        fund: ProvidentFund,
        data: ProvidentFundEntryCreate,
        user_id,
        today: date | None = None,
    ):
        ProvidentFundEntryService.validate(db, fund, data, user_id, today=today)
        entry = ProvidentFundEntry(
            **data.model_dump(),
            provident_fund_id=fund.id,
            user_id=user_id,
        )
        db.add(entry)
        db.commit()
        return ProvidentFundEntryService.get_mapped(db, fund, entry.id, today)

    @staticmethod
    def update(
        db: Session,
        fund: ProvidentFund,
        entry_id,
        data: ProvidentFundEntryUpdate,
        user_id,
        today: date | None = None,
    ):
        entry = ProvidentFundEntryService.get_by_id(db, fund, entry_id)
        if entry is None:
            return None
        ProvidentFundEntryService.validate(db, fund, data, user_id, entry, today)
        for key, value in data.model_dump().items():
            setattr(entry, key, value)
        db.commit()
        return ProvidentFundEntryService.get_mapped(db, fund, entry_id, today)

    @staticmethod
    def delete(db: Session, fund: ProvidentFund, entry_id):
        entry = ProvidentFundEntryService.get_by_id(db, fund, entry_id)
        if entry is None:
            return False
        ProvidentFundEntryService.ensure_open(fund)
        # a linked bank transaction is kept
        db.delete(entry)
        db.commit()
        return True

    # -----------------------------
    # Interest of a year (edit the calculated interest)
    # -----------------------------
    @staticmethod
    def interest_entry(fund: ProvidentFund, financial_year: int):
        return next(
            (
                x for x in fund.entries
                if x.entry_type == EntryType.INTEREST and x.interest_fy == financial_year
            ),
            None,
        )

    @staticmethod
    def set_interest(
        db: Session,
        fund: ProvidentFund,
        financial_year: int,
        data: ProvidentFundInterestUpdate,
        user_id,
        today: date | None = None,
    ):
        """
        Records / changes the interest of a financial year - it replaces
        the calculated interest of that year. Dated 31 March of the year by
        default (today while the year is running, e.g. a final settlement).
        """
        today = today or date.today()
        entry_date = data.entry_date or min(financial_year_end(financial_year), today)
        payload = ProvidentFundEntryCreate(
            entry_date=entry_date,
            entry_type=EntryType.INTEREST,
            amount=data.amount,
            employee_share=data.employee_share,
            employer_share=data.employer_share,
            interest_fy=financial_year,
            remarks=data.remarks,
        )

        existing = ProvidentFundEntryService.interest_entry(fund, financial_year)
        if existing is None:
            return ProvidentFundEntryService.create(db, fund, payload, user_id, today)
        return ProvidentFundEntryService.update(db, fund, existing.id, payload, user_id, today)

    @staticmethod
    def reset_interest(db: Session, fund: ProvidentFund, financial_year: int):
        """Removes the interest entry of the year - back to the calculated interest."""
        existing = ProvidentFundEntryService.interest_entry(fund, financial_year)
        if existing is None:
            return False
        return ProvidentFundEntryService.delete(db, fund, existing.id)
