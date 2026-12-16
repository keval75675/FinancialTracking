import uuid
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.models import Transaction
from app.schemas.schemas import TransactionSplitItem

MIN_SPLIT_PARTS = 2


def money(value) -> Decimal:
    """Rounds to 2 decimals (half up) so float noise never fails a comparison."""
    return Decimal(str(value)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


class TransactionSplitService:
    """
    A transaction split across several categories / sub categories is
    stored as ONE ROW PER PART. All parts share a split_group_id and
    their amounts add up to the original amount.

    Because every part is a normal transaction, the dashboard reports,
    filters, exports and account balances keep working unchanged.
    """

    # -----------------------------
    # Parsing / validation
    # -----------------------------
    @staticmethod
    def parse_splits(raw_splits) -> list[TransactionSplitItem]:
        """
        Converts the loosely typed split list coming from the import /
        bulk save payload (list of dicts) into TransactionSplitItem objects.
        Raises ValueError with a readable message when a part is malformed.
        """
        if not isinstance(raw_splits, list):
            raise ValueError("splits must be a list")

        parsed = []
        for index, item in enumerate(raw_splits, start=1):
            if isinstance(item, TransactionSplitItem):
                parsed.append(item)
                continue
            try:
                parsed.append(TransactionSplitItem(**(item or {})))
            except Exception:
                raise ValueError(
                    f"Split {index} is invalid: amount and category are required"
                )
        return parsed

    @staticmethod
    def validate_splits(
        total_amount,
        splits: list[TransactionSplitItem],
    ) -> list[TransactionSplitItem]:
        """
        Rules
        - at least two parts
        - every part has a non-zero amount with the same sign as the total
        - every part has a category
        - the parts add up exactly (2 decimals) to the total amount
        """
        if splits is None or len(splits) < MIN_SPLIT_PARTS:
            raise ValueError(
                f"A split transaction needs at least {MIN_SPLIT_PARTS} parts"
            )

        total = money(total_amount)
        if total == 0:
            raise ValueError("Cannot split a transaction with zero amount")

        for index, split in enumerate(splits, start=1):
            part = money(split.amount)

            if part == 0:
                raise ValueError(f"Split {index}: amount must not be zero")

            if (part > 0) != (total > 0):
                raise ValueError(
                    f"Split {index}: amount must have the same sign as the "
                    f"transaction amount"
                )

            if not split.category_id:
                raise ValueError(f"Split {index}: category is required")

        allocated = sum(money(split.amount) for split in splits)
        if allocated != total:
            raise ValueError(
                f"Split amounts ({allocated}) must add up to the transaction "
                f"amount ({total})"
            )

        return splits

    # -----------------------------
    # Building rows
    # -----------------------------
    @staticmethod
    def new_group_id() -> str:
        return str(uuid.uuid4())

    @staticmethod
    def build_transactions(
        *,
        txn_date,
        description,
        type_id,
        account_id,
        user_id,
        splits: list[TransactionSplitItem],
        hash_val=None,
        split_group_id=None,
    ) -> list[Transaction]:
        """
        Creates (but does not add / commit) one Transaction per split part.
        The description of a part defaults to the parent description; when
        the part has its own note it is appended for readability.
        """
        group_id = split_group_id or TransactionSplitService.new_group_id()
        rows = []

        for split in splits:
            part_description = description
            note = (split.description or "").strip()
            if note:
                part_description = f"{description} - {note}" if description else note

            rows.append(
                Transaction(
                    txn_date=txn_date,
                    description=part_description,
                    amount=float(money(split.amount)),
                    type_id=type_id,
                    category_id=split.category_id,
                    subcategory_id=split.subcategory_id,
                    account_id=account_id,
                    user_id=user_id,
                    hash=hash_val,
                    split_group_id=group_id,
                )
            )

        return rows

    # -----------------------------
    # Saved transactions
    # -----------------------------
    @staticmethod
    def split_existing(
        txn: Transaction,
        splits: list[TransactionSplitItem],
    ) -> list[Transaction]:
        """
        Converts an already saved transaction into split parts.

        The existing row becomes the FIRST part (it keeps its id, hash and
        account), the remaining parts are returned as new rows for the
        caller to add. A row that is already part of a split keeps its
        group id, so the group total stays intact. The account balance is
        unaffected because the parts add up to the original amount.
        """
        group_id = txn.split_group_id or TransactionSplitService.new_group_id()

        rows = TransactionSplitService.build_transactions(
            txn_date=txn.txn_date,
            description=txn.description,
            type_id=txn.type_id,
            account_id=txn.account_id,
            user_id=txn.user_id,
            splits=splits,
            hash_val=txn.hash,
            split_group_id=group_id,
        )

        first, *others = rows
        txn.description = first.description
        txn.amount = first.amount
        txn.category_id = first.category_id
        txn.subcategory_id = first.subcategory_id
        txn.split_group_id = group_id

        return others

    @staticmethod
    def merge_group(
        db: Session,
        user_id: int,
        split_group_id: str,
        category_id=None,
        subcategory_id=None,
    ):
        """
        Undo of a split: keeps the oldest part, gives it the summed amount
        (and optionally a category), deletes the other parts and clears the
        group id. Returns the kept row, or None when the group is unknown.
        """
        parts = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == user_id,
                Transaction.split_group_id == split_group_id,
            )
            .order_by(Transaction.id)
            .all()
        )
        if not parts:
            return None

        keep, *others = parts
        keep.amount = float(sum(money(part.amount) for part in parts))
        keep.split_group_id = None

        if category_id is not None:
            keep.category_id = category_id
            keep.subcategory_id = subcategory_id

        for part in others:
            db.delete(part)

        return keep

    @staticmethod
    def get_group_parts(
        db: Session,
        user_id: int,
        split_group_id: str,
    ) -> list[Transaction]:
        return (
            db.query(Transaction)
            .filter(
                Transaction.user_id == user_id,
                Transaction.split_group_id == split_group_id,
            )
            .order_by(Transaction.id)
            .all()
        )

    @staticmethod
    def cleanup_groups(
        db: Session,
        user_id: int,
        group_ids,
    ) -> int:
        """
        Called after parts were deleted. A group with a single remaining
        part is no longer a split - the badge / group id is removed from
        that row. Returns the number of rows that were un-flagged.
        """
        group_ids = [g for g in set(group_ids or []) if g]
        if not group_ids:
            return 0

        # make sure pending deletes are visible to the count query
        db.flush()

        lonely = (
            db.query(Transaction.split_group_id)
            .filter(
                Transaction.user_id == user_id,
                Transaction.split_group_id.in_(group_ids),
            )
            .group_by(Transaction.split_group_id)
            .having(func.count(Transaction.id) == 1)
            .all()
        )
        lonely_ids = [row.split_group_id for row in lonely]
        if not lonely_ids:
            return 0

        rows = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == user_id,
                Transaction.split_group_id.in_(lonely_ids),
            )
            .all()
        )
        for row in rows:
            row.split_group_id = None

        return len(rows)

    # -----------------------------
    # Read helpers
    # -----------------------------
    @staticmethod
    def get_group_summary(
        db: Session,
        user_id: int,
        group_ids,
    ) -> dict:
        """
        Returns {split_group_id: {"count": n, "total": Decimal}} for the
        given groups so a page of transactions can show "Split 1 of 3 -
        total X" without loading every part.
        """
        group_ids = [g for g in set(group_ids or []) if g]
        if not group_ids:
            return {}

        rows = (
            db.query(
                Transaction.split_group_id,
                func.count(Transaction.id).label("count"),
                func.sum(Transaction.amount).label("total"),
            )
            .filter(
                Transaction.user_id == user_id,
                Transaction.split_group_id.in_(group_ids),
            )
            .group_by(Transaction.split_group_id)
            .all()
        )

        return {
            row.split_group_id: {
                "count": int(row.count),
                "total": money(row.total or 0),
            }
            for row in rows
        }
