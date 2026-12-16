from datetime import date
from decimal import Decimal

from app.models.models import Account, Transaction


def get_balance(db_session, account_id):
    db_session.expire_all()
    return Decimal(str(db_session.get(Account, account_id).current_balance))


def list_transactions(client, **params):
    response = client.get("/transactions", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def split_payload(seed, **overrides):
    return {
        "txn_date": "2025-03-01",
        "description": "BigBasket",
        "amount": -1000,
        "type_id": seed["expense_type_id"],
        "account_id": seed["bank_account_id"],
        "splits": [
            {
                "amount": -600,
                "category_id": seed["food_id"],
                "subcategory_id": seed["groceries_id"],
                "description": "Vegetables",
            },
            {
                "amount": -400,
                "category_id": seed["household_id"],
                "subcategory_id": seed["cleaning_id"],
            },
        ],
        **overrides,
    }


# -----------------------------
# POST /transactions (single add)
# -----------------------------
def test_create_split_transaction_creates_one_row_per_part(client, seed, db_session):
    response = client.post("/transactions", json=split_payload(seed))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["message"] == "Transaction created"
    assert body["split_count"] == 2
    assert body["split_group_id"]

    rows = db_session.query(Transaction).order_by(Transaction.amount.desc()).all()
    assert len(rows) == 2
    assert {r.split_group_id for r in rows} == {body["split_group_id"]}
    assert [float(r.amount) for r in rows] == [-400.0, -600.0]
    assert {r.category_id for r in rows} == {seed["food_id"], seed["household_id"]}
    assert all(r.user_id == 1 for r in rows)
    assert all(r.account_id == seed["bank_account_id"] for r in rows)
    assert all(r.type_id == seed["expense_type_id"] for r in rows)

    # part note is appended to the description
    descriptions = sorted(r.description for r in rows)
    assert descriptions == ["BigBasket", "BigBasket - Vegetables"]


def test_create_split_updates_account_balance_once_with_the_total(client, seed, db_session):
    before = get_balance(db_session, seed["bank_account_id"])

    client.post("/transactions", json=split_payload(seed))

    assert get_balance(db_session, seed["bank_account_id"]) == before - Decimal("1000")


def test_create_split_ignores_top_level_category(client, seed, db_session):
    payload = split_payload(seed, category_id=seed["salary_id"], subcategory_id=None)
    response = client.post("/transactions", json=payload)
    assert response.status_code == 200

    categories = {r.category_id for r in db_session.query(Transaction).all()}
    assert seed["salary_id"] not in categories


def test_create_without_splits_is_unchanged(client, seed, db_session):
    payload = split_payload(seed, splits=None, category_id=seed["food_id"])
    response = client.post("/transactions", json=payload)
    assert response.status_code == 200
    assert response.json() == {"message": "Transaction created"}

    rows = db_session.query(Transaction).all()
    assert len(rows) == 1
    assert rows[0].split_group_id is None


def test_create_split_validation_errors(client, seed, db_session):
    # does not add up
    bad = split_payload(seed)
    bad["splits"][1]["amount"] = -300
    response = client.post("/transactions", json=bad)
    assert response.status_code == 422
    assert "must add up" in response.text

    # only one part
    bad = split_payload(seed)
    bad["splits"] = [{"amount": -1000, "category_id": seed["food_id"]}]
    response = client.post("/transactions", json=bad)
    assert response.status_code == 422
    assert "at least 2 parts" in response.text

    # sign mismatch
    bad = split_payload(seed)
    bad["splits"] = [
        {"amount": -1500, "category_id": seed["food_id"]},
        {"amount": 500, "category_id": seed["household_id"]},
    ]
    response = client.post("/transactions", json=bad)
    assert response.status_code == 422
    assert "same sign" in response.text

    # missing category on a part
    bad = split_payload(seed)
    del bad["splits"][0]["category_id"]
    response = client.post("/transactions", json=bad)
    assert response.status_code == 422

    # nothing was written
    assert db_session.query(Transaction).count() == 0
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("10000")


# -----------------------------
# POST /transactions/save (bulk add / import)
# -----------------------------
def test_save_mixes_plain_and_split_rows(client, seed, db_session):
    payload = {
        "data": [
            {
                "txn_date": "2025-03-01",
                "description": "Coffee",
                "amount": -150,
                "type_id": seed["expense_type_id"],
                "category_id": seed["food_id"],
                "subcategory_id": seed["dining_id"],
                "account_id": seed["bank_account_id"],
            },
            {
                "txn_date": "2025-03-02",
                "description": "Amazon",
                "amount": -2500.5,
                "type_id": seed["expense_type_id"],
                "category_id": None,
                "subcategory_id": None,
                "account_id": seed["bank_account_id"],
                "splits": [
                    {"amount": -2000.25, "category_id": seed["household_id"]},
                    {"amount": -500.25, "category_id": seed["food_id"], "subcategory_id": seed["groceries_id"]},
                ],
            },
        ]
    }

    response = client.post("/transactions/save", json=payload)
    assert response.status_code == 200, response.text
    # no EMI already recorded (EMI auto-pay / loan payment) among the rows
    assert response.json() == {"message": "Saved", "saved": 3, "split_transactions": 1, "emi_matched": 0, "emi_matches": []}

    rows = db_session.query(Transaction).order_by(Transaction.id).all()
    assert len(rows) == 3

    coffee, part_a, part_b = rows
    assert coffee.split_group_id is None
    assert part_a.split_group_id == part_b.split_group_id
    assert part_a.split_group_id is not None
    assert float(part_a.amount) + float(part_b.amount) == -2500.5

    # both parts keep the hash of the original imported row
    assert part_a.hash == part_b.hash
    assert part_a.hash != coffee.hash

    # balance: -150 - 2500.5
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("7349.50")


def test_save_reports_row_number_on_invalid_split(client, seed, db_session):
    payload = {
        "data": [
            {
                "txn_date": "2025-03-01",
                "description": "Coffee",
                "amount": -150,
                "type_id": seed["expense_type_id"],
                "category_id": seed["food_id"],
                "subcategory_id": None,
                "account_id": seed["bank_account_id"],
            },
            {
                "txn_date": "2025-03-02",
                "description": "Amazon",
                "amount": -1000,
                "type_id": seed["expense_type_id"],
                "category_id": None,
                "subcategory_id": None,
                "account_id": seed["bank_account_id"],
                "splits": [
                    {"amount": -700, "category_id": seed["household_id"]},
                    {"amount": -200, "category_id": seed["food_id"]},
                ],
            },
        ]
    }

    response = client.post("/transactions/save", json=payload)
    assert response.status_code == 400
    assert response.json()["detail"].startswith("Row 2:")
    assert "must add up" in response.json()["detail"]

    # the whole batch is rejected - nothing committed
    assert db_session.query(Transaction).count() == 0
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("10000")


def test_save_rejects_malformed_split_part(client, seed):
    payload = {
        "data": [
            {
                "txn_date": "2025-03-02",
                "description": "Amazon",
                "amount": -1000,
                "type_id": seed["expense_type_id"],
                "category_id": None,
                "subcategory_id": None,
                "account_id": seed["bank_account_id"],
                "splits": [{"amount": -700}, {"amount": -300, "category_id": seed["food_id"]}],
            }
        ]
    }
    response = client.post("/transactions/save", json=payload)
    assert response.status_code == 400
    assert response.json()["detail"] == "Row 1: Split 1 is invalid: amount and category are required"


def test_save_with_empty_splits_list_is_a_plain_transaction(client, seed, db_session):
    payload = {
        "data": [
            {
                "txn_date": "2025-03-02",
                "description": "Amazon",
                "amount": -1000,
                "type_id": seed["expense_type_id"],
                "category_id": seed["food_id"],
                "subcategory_id": None,
                "account_id": seed["bank_account_id"],
                "splits": [],
            }
        ]
    }
    response = client.post("/transactions/save", json=payload)
    assert response.status_code == 200
    assert response.json()["split_transactions"] == 0
    assert db_session.query(Transaction).one().split_group_id is None


# -----------------------------
# GET /transactions
# -----------------------------
def test_list_exposes_split_info(client, seed):
    client.post("/transactions", json=split_payload(seed))
    client.post(
        "/transactions",
        json=split_payload(seed, description="Coffee", amount=-150, splits=None, category_id=seed["food_id"]),
    )

    items = list_transactions(client)["items"]
    assert len(items) == 3

    by_description = {item["description"]: item for item in items}

    plain = by_description["Coffee"]
    assert plain["split_group_id"] is None
    assert plain["split_count"] is None
    assert plain["split_total"] is None

    part = by_description["BigBasket - Vegetables"]
    assert part["split_group_id"]
    assert part["split_count"] == 2
    assert Decimal(str(part["split_total"])) == Decimal("-1000.00")
    assert Decimal(str(part["amount"])) == Decimal("-600")
    assert part["category_name"] == "Food"
    assert part["subcategory_name"] == "Groceries"

    other = by_description["BigBasket"]
    assert other["split_group_id"] == part["split_group_id"]
    assert other["category_name"] == "Household"


def test_list_filters_by_split_group(client, seed):
    created = client.post("/transactions", json=split_payload(seed)).json()
    client.post("/transactions", json=split_payload(seed, description="Second"))

    assert list_transactions(client)["total"] == 4

    result = list_transactions(client, split_group_id=created["split_group_id"])
    assert result["total"] == 2
    assert {item["split_group_id"] for item in result["items"]} == {created["split_group_id"]}
    assert sum(Decimal(str(item["amount"])) for item in result["items"]) == Decimal("-1000")


def test_list_filters_parts_by_category(client, seed):
    client.post("/transactions", json=split_payload(seed))

    food = list_transactions(client, category_id=seed["food_id"])
    assert food["total"] == 1
    assert Decimal(str(food["items"][0]["amount"])) == Decimal("-600")

    household = list_transactions(client, category_id=seed["household_id"])
    assert household["total"] == 1
    assert Decimal(str(household["items"][0]["amount"])) == Decimal("-400")


def test_split_summary_is_user_scoped(client, seed, db_session):
    created = client.post("/transactions", json=split_payload(seed)).json()

    # another user's row sneaking into the same group must not be counted
    db_session.add(
        Transaction(
            txn_date=date(2025, 3, 1),
            description="Other user",
            amount=-999,
            account_id=seed["bank_account_id"],
            user_id=2,
            split_group_id=created["split_group_id"],
        )
    )
    db_session.commit()

    items = list_transactions(client)["items"]
    assert len(items) == 2
    assert all(item["split_count"] == 2 for item in items)
    assert all(Decimal(str(item["split_total"])) == Decimal("-1000.00") for item in items)


# -----------------------------
# Editing / deleting a single part keeps working
# -----------------------------
def test_update_and_delete_single_part(client, seed, db_session):
    client.post("/transactions", json=split_payload(seed))
    items = list_transactions(client)["items"]
    part = next(item for item in items if item["category_name"] == "Household")

    response = client.put(
        f"/transactions/{part['id']}",
        json={
            "txn_date": part["txn_date"],
            "description": part["description"],
            "amount": part["amount"],
            "type_id": part["type_id"],
            "category_id": seed["food_id"],
            "subcategory_id": seed["dining_id"],
            "account_id": part["account_id"],
        },
    )
    assert response.status_code == 200
    updated = db_session.get(Transaction, part["id"])
    db_session.refresh(updated)
    assert updated.category_id == seed["food_id"]
    assert updated.split_group_id == part["split_group_id"]  # still part of the group

    response = client.delete(f"/transactions/{part['id']}")
    assert response.status_code == 200
    remaining = list_transactions(client)["items"]
    assert len(remaining) == 1
    # the single remaining part is a plain transaction again
    assert remaining[0]["split_group_id"] is None
    assert remaining[0]["split_count"] is None
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("9400")


# -----------------------------
# Splitting a saved transaction
# -----------------------------
def create_plain(client, seed, **overrides):
    payload = split_payload(seed, splits=None, category_id=seed["food_id"], **overrides)
    assert client.post("/transactions", json=payload).status_code == 200
    return list_transactions(client, search=payload["description"])["items"][0]


def test_split_saved_transaction(client, seed, db_session):
    saved = create_plain(client, seed)
    before = get_balance(db_session, seed["bank_account_id"])

    response = client.post(
        f"/transactions/{saved['id']}/split",
        json={
            "splits": [
                {"amount": -600, "category_id": seed["food_id"], "subcategory_id": seed["groceries_id"], "description": "Veg"},
                {"amount": -400, "category_id": seed["household_id"]},
            ]
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["message"] == "Transaction split"
    assert body["split_count"] == 2
    assert body["ids"][0] == saved["id"]
    assert len(body["ids"]) == 2

    items = list_transactions(client)["items"]
    assert len(items) == 2
    by_id = {item["id"]: item for item in items}

    original = by_id[saved["id"]]
    assert Decimal(str(original["amount"])) == Decimal("-600")
    assert original["category_name"] == "Food"
    assert original["subcategory_name"] == "Groceries"
    assert original["description"] == "BigBasket - Veg"
    assert original["split_group_id"] == body["split_group_id"]
    assert original["split_count"] == 2
    assert Decimal(str(original["split_total"])) == Decimal("-1000.00")

    new_part = by_id[body["ids"][1]]
    assert Decimal(str(new_part["amount"])) == Decimal("-400")
    assert new_part["category_name"] == "Household"
    assert new_part["split_group_id"] == body["split_group_id"]

    # balance is untouched - the parts add up to the original amount
    assert get_balance(db_session, seed["bank_account_id"]) == before


def test_split_saved_transaction_validation_and_not_found(client, seed, db_session):
    saved = create_plain(client, seed)

    response = client.post(
        f"/transactions/{saved['id']}/split",
        json={"splits": [{"amount": -600, "category_id": seed["food_id"]}, {"amount": -300, "category_id": seed["household_id"]}]},
    )
    assert response.status_code == 400
    assert "must add up" in response.json()["detail"]

    response = client.post(
        f"/transactions/{saved['id']}/split",
        json={"splits": [{"amount": -1000, "category_id": seed["food_id"]}]},
    )
    assert response.status_code == 400
    assert "at least 2 parts" in response.json()["detail"]

    response = client.post(
        "/transactions/999999/split",
        json={"splits": [{"amount": -600, "category_id": 1}, {"amount": -400, "category_id": 2}]},
    )
    assert response.status_code == 404

    # nothing changed
    assert db_session.query(Transaction).count() == 1
    assert db_session.query(Transaction).one().split_group_id is None


def test_split_saved_transaction_is_user_scoped(client, seed, db_session):
    db_session.add(
        Transaction(
            id=500,
            txn_date=date(2025, 3, 1),
            description="Other user",
            amount=-100,
            account_id=seed["bank_account_id"],
            user_id=2,
        )
    )
    db_session.commit()

    response = client.post(
        "/transactions/500/split",
        json={"splits": [{"amount": -60, "category_id": 1}, {"amount": -40, "category_id": 2}]},
    )
    assert response.status_code == 404


def test_split_a_part_again_keeps_the_group_total(client, seed):
    created = client.post("/transactions", json=split_payload(seed)).json()
    part = next(item for item in list_transactions(client)["items"] if item["category_name"] == "Household")

    response = client.post(
        f"/transactions/{part['id']}/split",
        json={"splits": [{"amount": -250, "category_id": seed["household_id"]}, {"amount": -150, "category_id": seed["food_id"]}]},
    )
    assert response.status_code == 200
    assert response.json()["split_group_id"] == created["split_group_id"]

    items = list_transactions(client, split_group_id=created["split_group_id"])["items"]
    assert len(items) == 3
    assert all(item["split_count"] == 3 for item in items)
    assert all(Decimal(str(item["split_total"])) == Decimal("-1000.00") for item in items)


def test_update_with_splits_converts_the_saved_transaction(client, seed, db_session):
    saved = create_plain(client, seed)

    response = client.put(
        f"/transactions/{saved['id']}",
        json={
            "txn_date": "2025-03-05",
            "description": "BigBasket (edited)",
            "amount": -1200,  # amount changed as well
            "type_id": seed["expense_type_id"],
            "category_id": None,
            "subcategory_id": None,
            "account_id": seed["bank_account_id"],
            "splits": [
                {"amount": -700, "category_id": seed["food_id"]},
                {"amount": -500, "category_id": seed["household_id"]},
            ],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["split_count"] == 2

    items = list_transactions(client)["items"]
    assert len(items) == 2
    assert {item["description"] for item in items} == {"BigBasket (edited)"}
    assert {item["txn_date"] for item in items} == {"2025-03-05"}
    assert sorted(Decimal(str(item["amount"])) for item in items) == [Decimal("-700"), Decimal("-500")]

    # balance moved by the amount difference only (-1000 -> -1200)
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("8800")


def test_update_with_splits_that_do_not_match_the_new_amount_is_rejected(client, seed):
    saved = create_plain(client, seed)
    response = client.put(
        f"/transactions/{saved['id']}",
        json={
            "txn_date": "2025-03-05",
            "description": "x",
            "amount": -1200,
            "type_id": seed["expense_type_id"],
            "account_id": seed["bank_account_id"],
            "splits": [{"amount": -700, "category_id": 1}, {"amount": -300, "category_id": 2}],
        },
    )
    assert response.status_code == 422


# -----------------------------
# Merging (unsplit)
# -----------------------------
def test_merge_split_group(client, seed, db_session):
    created = client.post("/transactions", json=split_payload(seed)).json()
    before = get_balance(db_session, seed["bank_account_id"])

    response = client.post(f"/transactions/split-group/{created['split_group_id']}/merge")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["message"] == "Transactions merged"
    assert Decimal(str(body["amount"])) == Decimal("-1000")

    items = list_transactions(client)["items"]
    assert len(items) == 1
    merged = items[0]
    assert merged["id"] == body["id"]
    assert Decimal(str(merged["amount"])) == Decimal("-1000")
    assert merged["split_group_id"] is None
    assert merged["split_count"] is None
    # category of the first (oldest) part is kept
    assert merged["category_name"] == "Food"
    assert get_balance(db_session, seed["bank_account_id"]) == before


def test_merge_with_explicit_category(client, seed):
    created = client.post("/transactions", json=split_payload(seed)).json()

    response = client.post(
        f"/transactions/split-group/{created['split_group_id']}/merge",
        json={"category_id": seed["household_id"], "subcategory_id": seed["cleaning_id"]},
    )
    assert response.status_code == 200

    merged = list_transactions(client)["items"][0]
    assert merged["category_name"] == "Household"
    assert merged["subcategory_name"] == "Cleaning"


def test_merge_unknown_or_foreign_group_is_404(client, seed, db_session):
    assert client.post("/transactions/split-group/does-not-exist/merge").status_code == 404

    db_session.add_all(
        [
            Transaction(txn_date=date(2025, 3, 1), description="a", amount=-1, user_id=2, split_group_id="foreign"),
            Transaction(txn_date=date(2025, 3, 1), description="b", amount=-1, user_id=2, split_group_id="foreign"),
        ]
    )
    db_session.commit()

    assert client.post("/transactions/split-group/foreign/merge").status_code == 404
    assert db_session.query(Transaction).filter(Transaction.split_group_id == "foreign").count() == 2


# -----------------------------
# Deleting parts of a split
# -----------------------------
def three_way_payload(seed):
    return split_payload(
        seed,
        amount=-1000,
        splits=[
            {"amount": -500, "category_id": seed["food_id"], "description": "A"},
            {"amount": -300, "category_id": seed["household_id"], "description": "B"},
            {"amount": -200, "category_id": seed["food_id"], "subcategory_id": seed["dining_id"], "description": "C"},
        ],
    )


def test_delete_one_part_keeps_the_other_parts_as_a_split(client, seed, db_session):
    created = client.post("/transactions", json=three_way_payload(seed)).json()
    items = list_transactions(client)["items"]
    part_b = next(item for item in items if item["description"].endswith("- B"))

    response = client.delete(f"/transactions/{part_b['id']}")
    assert response.status_code == 200
    assert response.json() == {
        "message": "Transaction deleted",
        "split_group_id": created["split_group_id"],
        "remaining_parts": 2,
    }

    remaining = list_transactions(client)["items"]
    assert len(remaining) == 2
    assert all(item["split_group_id"] == created["split_group_id"] for item in remaining)
    assert all(item["split_count"] == 2 for item in remaining)
    # group total now reflects the remaining parts
    assert all(Decimal(str(item["split_total"])) == Decimal("-700.00") for item in remaining)
    # only the deleted part is reversed on the balance
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("9300")


def test_delete_leaves_a_single_part_which_becomes_a_plain_transaction(client, seed, db_session):
    client.post("/transactions", json=split_payload(seed))
    items = list_transactions(client)["items"]
    food_part = next(item for item in items if item["category_name"] == "Food")

    response = client.delete(f"/transactions/{food_part['id']}")
    assert response.json()["remaining_parts"] == 1

    remaining = list_transactions(client)["items"]
    assert len(remaining) == 1
    assert remaining[0]["category_name"] == "Household"
    assert remaining[0]["split_group_id"] is None
    assert remaining[0]["split_count"] is None
    assert db_session.query(Transaction).one().split_group_id is None
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("9600")


def test_delete_plain_transaction_response_is_unchanged_in_spirit(client, seed):
    saved = create_plain(client, seed)
    response = client.delete(f"/transactions/{saved['id']}")
    assert response.status_code == 200
    assert response.json()["message"] == "Transaction deleted"
    assert response.json()["split_group_id"] is None
    assert response.json()["remaining_parts"] is None


def test_delete_entire_split_group(client, seed, db_session):
    created = client.post("/transactions", json=three_way_payload(seed)).json()
    client.post("/transactions", json=split_payload(seed, description="Keep me", splits=None, category_id=seed["food_id"]))
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("8000")

    response = client.delete(f"/transactions/split-group/{created['split_group_id']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["deleted"] == 3
    assert Decimal(str(body["amount"])) == Decimal("-1000")
    assert body["message"] == "Split transaction deleted (3 parts)"

    remaining = list_transactions(client)["items"]
    assert [item["description"] for item in remaining] == ["Keep me"]
    # the full original amount is reversed
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("9000")


def test_delete_split_group_unknown_or_foreign_is_404(client, seed, db_session):
    assert client.delete("/transactions/split-group/nope").status_code == 404

    db_session.add_all(
        [
            Transaction(txn_date=date(2025, 3, 1), description="a", amount=-1, user_id=2, split_group_id="foreign"),
            Transaction(txn_date=date(2025, 3, 1), description="b", amount=-1, user_id=2, split_group_id="foreign"),
        ]
    )
    db_session.commit()

    assert client.delete("/transactions/split-group/foreign").status_code == 404
    assert db_session.query(Transaction).filter(Transaction.split_group_id == "foreign").count() == 2


def test_bulk_delete_cleans_up_groups_and_updates_balance(client, seed, db_session):
    created = client.post("/transactions", json=three_way_payload(seed)).json()
    plain = create_plain(client, seed, description="Coffee", amount=-150)
    items = list_transactions(client)["items"]
    part_a = next(item for item in items if item["description"].endswith("- A"))
    part_b = next(item for item in items if item["description"].endswith("- B"))
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("8850")

    response = client.post("/transactions/bulk-delete", json=[part_a["id"], part_b["id"], plain["id"], 999999])
    assert response.status_code == 200
    assert response.json()["message"] == "3 records deleted"

    remaining = list_transactions(client)["items"]
    assert len(remaining) == 1
    assert remaining[0]["description"] == "BigBasket - C"
    # the last part of the group is a plain transaction again
    assert remaining[0]["split_group_id"] is None
    assert remaining[0]["split_count"] is None
    assert db_session.query(Transaction).filter(Transaction.split_group_id == created["split_group_id"]).count() == 0
    # balance reversed for the three deleted rows: -500 -300 -150
    assert get_balance(db_session, seed["bank_account_id"]) == Decimal("9800")


def test_bulk_delete_keeps_group_when_two_or_more_parts_remain(client, seed):
    created = client.post("/transactions", json=three_way_payload(seed)).json()
    items = list_transactions(client)["items"]
    part_c = next(item for item in items if item["description"].endswith("- C"))

    client.post("/transactions/bulk-delete", json=[part_c["id"]])

    remaining = list_transactions(client)["items"]
    assert len(remaining) == 2
    assert all(item["split_group_id"] == created["split_group_id"] for item in remaining)
    assert all(item["split_count"] == 2 for item in remaining)
