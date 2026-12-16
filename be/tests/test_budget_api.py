import uuid
from datetime import date, timedelta
from decimal import Decimal

from app.models.budget import Budget, BudgetItem
from app.models.models import Category, SubCategory

API = "/budgets"


def create_budget(client, payload, **overrides):
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def item_lines(data):
    """[(category, sub category, amount)] - easy to compare."""
    return [
        (x["category_name"], x["subcategory_name"], Decimal(x["amount"]))
        for x in data["items"]
    ]


# -----------------------------
# Create
# -----------------------------
def test_create_returns_plan_items_and_derived_totals(client, budget_payload):
    data = create_budget(client, budget_payload)

    assert data["id"]
    assert data["name"] == "Household Budget"
    assert data["period_type"] == "MONTHLY"
    assert data["start_date"] == "2025-01-01"
    assert data["end_date"] is None
    assert data["status"] == "ACTIVE"
    assert data["alert_percentage"] == 80
    assert data["remarks"] == "Family expenses"
    assert data["user_id"] == 1
    assert Decimal(data["expected_income"]) == Decimal("80000")

    # ordered by category, whole category line before sub category lines
    assert item_lines(data) == [
        ("Food", "Dining Out", Decimal("3000")),
        ("Food", "Groceries", Decimal("12000")),
        ("Household", None, Decimal("5000")),
    ]
    groceries = data["items"][1]
    assert groceries["id"]
    assert groceries["remarks"] == "Monthly groceries"

    assert data["items_count"] == 3
    assert Decimal(data["total_planned"]) == Decimal("20000")
    assert Decimal(data["planned_savings"]) == Decimal("60000")


def test_create_uses_defaults(client, budget_payload):
    payload = {k: v for k, v in budget_payload.items() if k not in ("period_type", "alert_percentage", "expected_income")}
    data = create_budget(client, payload)

    assert data["period_type"] == "MONTHLY"
    assert data["alert_percentage"] == 80
    assert data["expected_income"] is None
    assert data["planned_savings"] is None


def test_create_rounds_amounts(client, budget_payload, seed):
    data = create_budget(
        client,
        budget_payload,
        expected_income="1000.555",
        items=[{"category_id": seed["household_id"], "amount": "99.995"}],
    )
    assert Decimal(data["items"][0]["amount"]) == Decimal("100.00")
    assert Decimal(data["expected_income"]) == Decimal("1000.56")


def test_client_cannot_set_status_or_user_on_create(client, budget_payload):
    data = create_budget(client, budget_payload, status="ARCHIVED", user_id=2)
    assert data["status"] == "ACTIVE"
    assert data["user_id"] == 1


def test_text_fields_are_trimmed(client, budget_payload, seed):
    data = create_budget(
        client,
        budget_payload,
        name="  Home  ",
        remarks="   ",
        items=[{"category_id": seed["household_id"], "amount": "10", "remarks": " x "}],
    )
    assert data["name"] == "Home"
    assert data["remarks"] is None
    assert data["items"][0]["remarks"] == "x"


def test_create_every_period_type(client, budget_payload):
    for period_type in ("MONTHLY", "QUARTERLY", "HALF_YEARLY", "YEARLY"):
        data = create_budget(client, budget_payload, name=period_type, period_type=period_type)
        assert data["period_type"] == period_type


def test_current_period_is_included(client, budget_payload):
    today = date.today()
    data = create_budget(client, budget_payload, start_date=today.isoformat())

    current = data["current_period"]
    assert current["period"]["index"] == 0
    assert current["period"]["start_date"] == today.isoformat()
    assert current["period"]["is_current"] is True
    assert Decimal(current["total_planned"]) == Decimal("20000")
    assert Decimal(current["total_spent"]) == Decimal("0")
    assert current["status"] == "ON_TRACK"


def test_current_period_is_empty_outside_the_budget(client, budget_payload):
    future = (date.today() + timedelta(days=40)).isoformat()
    assert create_budget(client, budget_payload, name="Future", start_date=future)["current_period"] is None

    ended = create_budget(client, budget_payload, name="Ended", start_date="2020-01-01", end_date="2020-12-31")
    assert ended["current_period"] is None


# -----------------------------
# Create - validation (422)
# -----------------------------
def test_create_rejects_invalid_payloads(client, budget_payload, seed):
    food, groceries = seed["food_id"], seed["groceries_id"]
    invalid = [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 151},
        {"period_type": "WEEKLY"},
        {"period_type": None},
        {"start_date": None},
        {"end_date": "2024-12-31"},
        {"expected_income": "-1"},
        {"alert_percentage": 0},
        {"alert_percentage": 101},
        {"items": []},
        {"items": None},
        {"items": [{"category_id": food, "amount": "0"}]},
        {"items": [{"category_id": food, "amount": "0.001"}]},
        {"items": [{"category_id": food, "amount": "-100"}]},
        {"items": [{"category_id": None, "amount": "100"}]},
        {"items": [{"category_id": food}]},
    ]
    for override in invalid:
        response = client.post(API, json={**budget_payload, **override})
        assert response.status_code == 422, (override, response.text)

    # duplicates / overlapping lines
    overlapping = [
        [{"category_id": food, "amount": "1"}, {"category_id": food, "amount": "2"}],
        [
            {"category_id": food, "subcategory_id": groceries, "amount": "1"},
            {"category_id": food, "subcategory_id": groceries, "amount": "2"},
        ],
        [
            {"category_id": food, "amount": "1"},
            {"category_id": food, "subcategory_id": groceries, "amount": "2"},
        ],
    ]
    for items in overlapping:
        response = client.post(API, json={**budget_payload, "items": items})
        assert response.status_code == 422, (items, response.text)


def test_validation_messages(client, budget_payload, seed):
    food, groceries = seed["food_id"], seed["groceries_id"]

    def message(**override):
        response = client.post(API, json={**budget_payload, **override})
        assert response.status_code == 422
        return response.json()["detail"][0]["msg"]

    assert "End date must be on or after start date" in message(end_date="2024-12-31")
    assert "At least one budget item is required" in message(items=[])
    assert "Amount must be greater than zero" in message(items=[{"category_id": food, "amount": "0"}])
    assert "can be added only once" in message(
        items=[{"category_id": food, "amount": "1"}, {"category_id": food, "amount": "2"}]
    )
    assert "as a whole or by sub category, not both" in message(
        items=[
            {"category_id": food, "amount": "1"},
            {"category_id": food, "subcategory_id": groceries, "amount": "2"},
        ]
    )


# -----------------------------
# Create - business rules (400)
# -----------------------------
def test_create_rejects_unknown_category(client, budget_payload):
    response = client.post(API, json={**budget_payload, "items": [{"category_id": 999, "amount": "1"}]})
    assert response.status_code == 400
    assert response.json()["detail"] == "Category not found."


def test_create_rejects_category_of_other_user(client, budget_payload, seed, db_session):
    db_session.add(Category(id=50, name="Other", type_id=seed["expense_type_id"], user_id=2))
    db_session.commit()

    response = client.post(API, json={**budget_payload, "items": [{"category_id": 50, "amount": "1"}]})
    assert response.status_code == 400
    assert response.json()["detail"] == "Category not found."


def test_create_accepts_shared_category(client, budget_payload, seed, db_session):
    # categories without user are visible to everyone
    db_session.add(Category(id=60, name="Shared", type_id=seed["expense_type_id"], user_id=None))
    db_session.commit()

    data = create_budget(client, budget_payload, items=[{"category_id": 60, "amount": "1"}])
    assert data["items"][0]["category_name"] == "Shared"


def test_create_rejects_subcategory_of_other_category(client, budget_payload, seed):
    response = client.post(
        API,
        json={
            **budget_payload,
            "items": [{"category_id": seed["household_id"], "subcategory_id": seed["groceries_id"], "amount": "1"}],
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Sub category does not belong to the selected category."


def test_create_rejects_unknown_subcategory(client, budget_payload, seed):
    response = client.post(
        API,
        json={**budget_payload, "items": [{"category_id": seed["food_id"], "subcategory_id": 999, "amount": "1"}]},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Sub category does not belong to the selected category."


def test_create_rejects_duplicate_name_case_insensitive(client, budget_payload):
    create_budget(client, budget_payload)
    response = client.post(API, json={**budget_payload, "name": "HOUSEHOLD budget"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Budget HOUSEHOLD budget already exists."


def test_duplicate_name_check_does_not_treat_wildcards_as_patterns(client, budget_payload):
    create_budget(client, budget_payload, name="Food-2025")
    # "_" / "%" are wildcards for LIKE - must be compared literally
    create_budget(client, budget_payload, name="Food_2025")
    create_budget(client, budget_payload, name="%")


def test_same_name_is_allowed_for_another_user(client, budget_payload, db_session):
    db_session.add(Budget(name="Household Budget", start_date=date(2025, 1, 1), user_id=2))
    db_session.commit()
    create_budget(client, budget_payload)


# -----------------------------
# Get / List
# -----------------------------
def test_get_by_id(client, budget_payload):
    created = create_budget(client, budget_payload)

    response = client.get(f"{API}/{created['id']}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == created["id"]
    assert item_lines(data) == item_lines(created)


def test_get_unknown_or_other_users_budget_returns_404(client, db_session):
    other = Budget(name="Theirs", start_date=date(2025, 1, 1), user_id=2)
    db_session.add(other)
    db_session.commit()

    for budget_id in (uuid.uuid4(), other.id):
        response = client.get(f"{API}/{budget_id}")
        assert response.status_code == 404
        assert response.json()["detail"] == "Budget not found"


def test_invalid_uuid_returns_422(client):
    assert client.get(f"{API}/not-a-uuid").status_code == 422


def test_list_only_returns_own_budgets(client, budget_payload, db_session):
    db_session.add(Budget(name="Theirs", start_date=date(2025, 1, 1), user_id=2))
    db_session.commit()
    create_budget(client, budget_payload)

    names = [x["name"] for x in client.get(API).json()]
    assert names == ["Household Budget"]


def test_list_orders_active_first_then_latest_start(client, budget_payload):
    old = create_budget(client, budget_payload, name="Old", start_date="2024-01-01")
    create_budget(client, budget_payload, name="New", start_date="2025-06-01")
    archived = create_budget(client, budget_payload, name="Archived", start_date="2026-01-01")
    client.put(f"{API}/{archived['id']}/status", json={"status": "ARCHIVED"})

    names = [x["name"] for x in client.get(API).json()]
    assert names == ["New", "Old", "Archived"]
    assert old["status"] == "ACTIVE"


def test_list_filters(client, budget_payload):
    create_budget(client, budget_payload, name="Monthly Home", remarks="flat")
    create_budget(client, budget_payload, name="Yearly Travel", period_type="YEARLY")
    archived = create_budget(client, budget_payload, name="Old Plan")
    client.put(f"{API}/{archived['id']}/status", json={"status": "ARCHIVED"})

    def names(**params):
        return sorted(x["name"] for x in client.get(API, params=params).json())

    assert names(status="ACTIVE") == ["Monthly Home", "Yearly Travel"]
    assert names(status="ARCHIVED") == ["Old Plan"]
    assert names(period_type="YEARLY") == ["Yearly Travel"]
    assert names(search="travel") == ["Yearly Travel"]
    assert names(search="FLAT") == ["Monthly Home"]  # remarks
    assert names(search="nothing") == []


# -----------------------------
# Update
# -----------------------------
def test_update_changes_plan_and_syncs_items(client, budget_payload, seed):
    created = create_budget(client, budget_payload)
    ids = {(x["category_id"], x["subcategory_id"]): x["id"] for x in created["items"]}
    groceries_key = (seed["food_id"], seed["groceries_id"])

    body = {
        **budget_payload,
        "name": "Home 2025",
        "period_type": "QUARTERLY",
        "end_date": "2025-12-31",
        "alert_percentage": 90,
        "expected_income": None,
        "items": [
            # kept, amount changed
            {"category_id": seed["food_id"], "subcategory_id": seed["groceries_id"], "amount": "15000"},
            # new line
            {"category_id": seed["salary_id"], "amount": "100"},
            # Household + Dining Out removed
        ],
    }
    response = client.put(f"{API}/{created['id']}", json=body)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["name"] == "Home 2025"
    assert data["period_type"] == "QUARTERLY"
    assert data["end_date"] == "2025-12-31"
    assert data["alert_percentage"] == 90
    assert data["expected_income"] is None
    assert data["planned_savings"] is None
    assert item_lines(data) == [
        ("Food", "Groceries", Decimal("15000")),
        ("Salary", None, Decimal("100")),
    ]
    # matched line keeps its id; remarks follow the payload (cleared here)
    groceries = data["items"][0]
    assert groceries["id"] == ids[groceries_key]
    assert groceries["remarks"] is None
    assert Decimal(data["total_planned"]) == Decimal("15100")


def test_update_removes_deleted_lines_from_database(client, budget_payload, seed, db_session):
    created = create_budget(client, budget_payload)
    client.put(
        f"{API}/{created['id']}",
        json={**budget_payload, "items": [{"category_id": seed["household_id"], "amount": "1"}]},
    )
    assert db_session.query(BudgetItem).count() == 1


def test_update_can_switch_category_from_sub_categories_to_whole(client, budget_payload, seed):
    created = create_budget(client, budget_payload)
    response = client.put(
        f"{API}/{created['id']}",
        json={**budget_payload, "items": [{"category_id": seed["food_id"], "amount": "15000"}]},
    )
    assert response.status_code == 200, response.text
    assert item_lines(response.json()) == [("Food", None, Decimal("15000"))]


def test_update_keeps_own_name_but_rejects_other_budget_name(client, budget_payload):
    created = create_budget(client, budget_payload)
    create_budget(client, budget_payload, name="Travel")

    # renaming to own name (different case) is fine
    response = client.put(f"{API}/{created['id']}", json={**budget_payload, "name": "household budget"})
    assert response.status_code == 200

    response = client.put(f"{API}/{created['id']}", json={**budget_payload, "name": "travel"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Budget travel already exists."


def test_update_validates_master_data(client, budget_payload):
    created = create_budget(client, budget_payload)
    response = client.put(
        f"{API}/{created['id']}",
        json={**budget_payload, "items": [{"category_id": 999, "amount": "1"}]},
    )
    assert response.status_code == 400
    # nothing changed
    assert len(client.get(f"{API}/{created['id']}").json()["items"]) == 3


def test_update_unknown_budget_returns_404(client, budget_payload):
    response = client.put(f"{API}/{uuid.uuid4()}", json=budget_payload)
    assert response.status_code == 404


def test_update_keeps_status(client, budget_payload):
    created = create_budget(client, budget_payload)
    client.put(f"{API}/{created['id']}/status", json={"status": "ARCHIVED"})

    response = client.put(f"{API}/{created['id']}", json={**budget_payload, "status": "ACTIVE"})
    assert response.json()["status"] == "ARCHIVED"


# -----------------------------
# Status (archive / restore)
# -----------------------------
def test_archive_and_restore(client, budget_payload):
    created = create_budget(client, budget_payload)

    response = client.put(f"{API}/{created['id']}/status", json={"status": "ARCHIVED"})
    assert response.status_code == 200
    assert response.json()["status"] == "ARCHIVED"
    assert len(response.json()["items"]) == 3

    response = client.put(f"{API}/{created['id']}/status", json={"status": "ACTIVE"})
    assert response.json()["status"] == "ACTIVE"


def test_status_validation(client, budget_payload):
    created = create_budget(client, budget_payload)
    assert client.put(f"{API}/{created['id']}/status", json={"status": "DELETED"}).status_code == 422
    assert client.put(f"{API}/{uuid.uuid4()}/status", json={"status": "ARCHIVED"}).status_code == 404


# -----------------------------
# Delete
# -----------------------------
def test_delete_removes_budget_and_items(client, budget_payload, db_session):
    created = create_budget(client, budget_payload)

    response = client.delete(f"{API}/{created['id']}")
    assert response.status_code == 200
    assert response.json() == {"message": "Budget deleted successfully"}

    assert client.get(f"{API}/{created['id']}").status_code == 404
    assert db_session.query(Budget).count() == 0
    assert db_session.query(BudgetItem).count() == 0


def test_delete_unknown_or_other_users_budget_returns_404(client, db_session):
    other = Budget(name="Theirs", start_date=date(2025, 1, 1), user_id=2)
    db_session.add(other)
    db_session.commit()

    assert client.delete(f"{API}/{uuid.uuid4()}").status_code == 404
    assert client.delete(f"{API}/{other.id}").status_code == 404
    assert db_session.query(Budget).count() == 1


# -----------------------------
# Master data changes
# -----------------------------
def test_renamed_category_is_shown_with_new_name(client, budget_payload, seed, db_session):
    created = create_budget(client, budget_payload)

    db_session.get(SubCategory, seed["groceries_id"]).name = "Supermarket"
    db_session.commit()

    data = client.get(f"{API}/{created['id']}").json()
    assert ("Food", "Supermarket", Decimal("12000")) in item_lines(data)
