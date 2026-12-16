from datetime import date

import pytest

from app.models.models import Transaction
from app.schemas.schemas import TransactionCreate, TransactionSplitItem
from app.services.transaction_split_service import (
    TransactionSplitService,
    money,
)


def split(amount, category_id=1, subcategory_id=None, description=None):
    return TransactionSplitItem(
        amount=amount,
        category_id=category_id,
        subcategory_id=subcategory_id,
        description=description,
    )


# -----------------------------
# money()
# -----------------------------
def test_money_rounds_half_up_to_two_decimals():
    assert str(money(10)) == "10.00"
    assert str(money(0.1 + 0.2)) == "0.30"
    assert str(money(-2.345)) == "-2.35"
    assert str(money("99.999")) == "100.00"


# -----------------------------
# validate_splits
# -----------------------------
def test_validate_accepts_parts_that_add_up_to_the_total():
    parts = [split(-600, 1), split(-400, 2, 3)]
    assert TransactionSplitService.validate_splits(-1000, parts) == parts


def test_validate_tolerates_float_noise():
    # 0.1 + 0.2 != 0.3 in floating point, but is equal once rounded to 2 dp
    parts = [split(-0.1), split(-0.2)]
    assert TransactionSplitService.validate_splits(-0.3, parts) == parts


def test_validate_accepts_income_splits():
    parts = [split(30000, 3), split(20000, 3)]
    assert TransactionSplitService.validate_splits(50000, parts) == parts


def test_validate_requires_at_least_two_parts():
    with pytest.raises(ValueError, match="at least 2 parts"):
        TransactionSplitService.validate_splits(-1000, [split(-1000)])

    with pytest.raises(ValueError, match="at least 2 parts"):
        TransactionSplitService.validate_splits(-1000, [])


def test_validate_rejects_zero_total():
    with pytest.raises(ValueError, match="zero amount"):
        TransactionSplitService.validate_splits(0, [split(-1), split(1)])


def test_validate_rejects_zero_part():
    with pytest.raises(ValueError, match="Split 2: amount must not be zero"):
        TransactionSplitService.validate_splits(-1000, [split(-1000), split(0)])


def test_validate_rejects_sign_mismatch():
    with pytest.raises(ValueError, match="Split 2: amount must have the same sign"):
        TransactionSplitService.validate_splits(-1000, [split(-1500), split(500)])


def test_validate_rejects_missing_category():
    with pytest.raises(ValueError, match="Split 1: category is required"):
        TransactionSplitService.validate_splits(
            -1000, [split(-500, category_id=0), split(-500)]
        )


def test_validate_rejects_parts_that_do_not_add_up():
    with pytest.raises(ValueError, match=r"Split amounts \(-900.00\) must add up to the transaction amount \(-1000.00\)"):
        TransactionSplitService.validate_splits(-1000, [split(-600), split(-300)])

    with pytest.raises(ValueError, match="must add up"):
        TransactionSplitService.validate_splits(-1000, [split(-600), split(-400.01)])


# -----------------------------
# parse_splits
# -----------------------------
def test_parse_splits_from_dicts():
    parsed = TransactionSplitService.parse_splits(
        [
            {"amount": -600, "category_id": 1, "subcategory_id": 2, "description": "Veg"},
            {"amount": -400, "category_id": 2},
        ]
    )
    assert [p.amount for p in parsed] == [-600, -400]
    assert parsed[0].subcategory_id == 2
    assert parsed[0].description == "Veg"
    assert parsed[1].subcategory_id is None


def test_parse_splits_passes_through_existing_items():
    item = split(-5)
    assert TransactionSplitService.parse_splits([item]) == [item]


def test_parse_splits_rejects_malformed_parts():
    with pytest.raises(ValueError, match="splits must be a list"):
        TransactionSplitService.parse_splits({"amount": -1})

    with pytest.raises(ValueError, match="Split 2 is invalid"):
        TransactionSplitService.parse_splits([{"amount": -1, "category_id": 1}, {"amount": -1}])

    with pytest.raises(ValueError, match="Split 1 is invalid"):
        TransactionSplitService.parse_splits([None, {"amount": -1, "category_id": 1}])


# -----------------------------
# build_transactions
# -----------------------------
def test_build_transactions_creates_one_row_per_part_sharing_a_group():
    rows = TransactionSplitService.build_transactions(
        txn_date=date(2025, 3, 1),
        description="BigBasket",
        type_id=1,
        account_id=7,
        user_id=42,
        splits=[split(-600.004, 1, 1, "Veg"), split(-400, 2, None, "  ")],
        hash_val="abc",
    )

    assert len(rows) == 2
    assert all(isinstance(r, Transaction) for r in rows)

    group_ids = {r.split_group_id for r in rows}
    assert len(group_ids) == 1
    assert len(group_ids.pop()) == 36  # uuid4 string

    first, second = rows
    assert first.amount == -600.0  # rounded to 2 decimals
    assert first.category_id == 1
    assert first.subcategory_id == 1
    assert first.description == "BigBasket - Veg"  # note appended
    assert second.description == "BigBasket"  # blank note ignored
    assert second.category_id == 2
    assert second.subcategory_id is None

    for row in rows:
        assert row.txn_date == date(2025, 3, 1)
        assert row.type_id == 1
        assert row.account_id == 7
        assert row.user_id == 42
        assert row.hash == "abc"


def test_build_transactions_uses_given_group_id_and_note_without_description():
    rows = TransactionSplitService.build_transactions(
        txn_date=date(2025, 3, 1),
        description="",
        type_id=None,
        account_id=1,
        user_id=1,
        splits=[split(-1, 1, None, "Only note"), split(-1, 2)],
        split_group_id="fixed-group",
    )
    assert [r.split_group_id for r in rows] == ["fixed-group", "fixed-group"]
    assert rows[0].description == "Only note"
    assert rows[0].hash is None


# -----------------------------
# Schema integration
# -----------------------------
def test_transaction_create_schema_validates_splits():
    payload = {
        "txn_date": "2025-03-01",
        "description": "BigBasket",
        "amount": -1000,
        "account_id": 1,
        "splits": [
            {"amount": -600, "category_id": 1},
            {"amount": -400, "category_id": 2},
        ],
    }
    data = TransactionCreate(**payload)
    assert len(data.splits) == 2

    with pytest.raises(ValueError, match="must add up"):
        TransactionCreate(**{**payload, "amount": -900})

    # no splits -> plain transaction, nothing to validate
    assert TransactionCreate(**{**payload, "splits": None}).splits is None


# -----------------------------
# split_existing
# -----------------------------
def make_saved_txn(**overrides):
    values = dict(
        id=10,
        txn_date=date(2025, 3, 1),
        description="BigBasket",
        amount=-1000,
        type_id=1,
        account_id=7,
        user_id=42,
        hash="abc",
        split_group_id=None,
    )
    values.update(overrides)
    return Transaction(**values)


def test_split_existing_turns_the_row_into_the_first_part_and_returns_the_rest():
    txn = make_saved_txn()

    others = TransactionSplitService.split_existing(txn, [split(-600, 1, 1, "Veg"), split(-400, 2)])

    # the saved row is now the first part
    assert txn.id == 10
    assert txn.amount == -600.0
    assert txn.category_id == 1
    assert txn.subcategory_id == 1
    assert txn.description == "BigBasket - Veg"
    assert txn.split_group_id and len(txn.split_group_id) == 36

    # the remaining parts are new rows in the same group, same account / hash
    assert len(others) == 1
    assert others[0].id is None
    assert others[0].amount == -400.0
    assert others[0].category_id == 2
    assert others[0].description == "BigBasket"
    assert others[0].split_group_id == txn.split_group_id
    assert others[0].account_id == 7
    assert others[0].user_id == 42
    assert others[0].hash == "abc"


def test_split_existing_keeps_the_group_of_an_already_split_row():
    txn = make_saved_txn(split_group_id="existing-group", amount=-400)

    others = TransactionSplitService.split_existing(txn, [split(-300, 1), split(-100, 2)])

    assert txn.split_group_id == "existing-group"
    assert others[0].split_group_id == "existing-group"


# -----------------------------
# cleanup_groups
# -----------------------------
def test_cleanup_groups_unflags_single_remaining_parts(db_session, seed):
    rows = [
        Transaction(txn_date=date(2025, 3, 1), description="lonely", amount=-1, user_id=1, split_group_id="g-lonely"),
        Transaction(txn_date=date(2025, 3, 1), description="pair a", amount=-1, user_id=1, split_group_id="g-pair"),
        Transaction(txn_date=date(2025, 3, 1), description="pair b", amount=-1, user_id=1, split_group_id="g-pair"),
        Transaction(txn_date=date(2025, 3, 1), description="other user", amount=-1, user_id=2, split_group_id="g-other"),
    ]
    db_session.add_all(rows)
    db_session.commit()

    assert TransactionSplitService.cleanup_groups(db_session, 1, ["g-lonely", "g-pair", "g-other", None]) == 1
    db_session.commit()

    by_desc = {r.description: r for r in db_session.query(Transaction).all()}
    assert by_desc["lonely"].split_group_id is None
    assert by_desc["pair a"].split_group_id == "g-pair"
    assert by_desc["pair b"].split_group_id == "g-pair"
    # user scoped - never touches another user's rows
    assert by_desc["other user"].split_group_id == "g-other"

    assert TransactionSplitService.cleanup_groups(db_session, 1, []) == 0
    assert TransactionSplitService.cleanup_groups(db_session, 1, ["unknown"]) == 0
