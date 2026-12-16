"""
Floating rate changes (e.g. a home loan linked to the repo rate).

The loan: 10 lakh @ 8.5% for 20 years, EMI 8678.24, first EMI 5 Feb 2025.
The Feb and Mar EMIs are paid, then the bank raises the rate to 9% from
1 Apr 2025:

    Feb  interest 1000000.00 x 8.5% / 12 = 7083.33   -> 998405.09 left
    Mar  interest  998405.09 x 8.5% / 12 = 7072.04   -> 996798.89 left
    Apr  interest  996798.89 x 9%   / 12 = 7475.99   (new rate)
"""
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models.liability import Liability, LiabilityRateChange
from app.schemas.liability import LiabilityRecordDueRequest
from app.services.liability_payment_service import LiabilityPaymentService
from app.services.liability_rate_change_service import LiabilityRateChangeService
from app.services.liability_service import LiabilityService
from app.utils.liability_calculator import calculate_emi

API = "/liabilities"

HIKE = {"effective_date": "2025-04-01", "interest_rate": "9", "adjustment": "TENURE"}


# -----------------------------
# Helpers
# -----------------------------
def get_model(db_session, liability_id):
    db_session.expire_all()
    return db_session.get(Liability, uuid.UUID(str(liability_id)))


def record_due(db_session, liability_id, up_to):
    return LiabilityPaymentService.record_due(
        db_session,
        get_model(db_session, liability_id),
        LiabilityRecordDueRequest(up_to=up_to),
        1,
        today=up_to,
    )


@pytest.fixture()
def loan(client, liability_payload, db_session):
    """Home loan with the Feb and Mar 2025 EMIs paid."""
    created = client.post(API, json=liability_payload).json()
    record_due(db_session, created["id"], date(2025, 3, 31))
    return created


def rates_url(liability_id):
    return f"{API}/{liability_id}/rate-changes"


def add_rate_change(client, liability_id, **body):
    response = client.post(rates_url(liability_id), json={**HIKE, **body})
    assert response.status_code == 200, response.text
    return response.json()


def ledger(client, liability_id):
    """[(date, rate, interest, principal, outstanding after)]"""
    return [
        (
            x["payment_date"],
            Decimal(x["interest_rate"]),
            Decimal(x["interest_paid"]),
            Decimal(x["principal_paid"]),
            Decimal(x["outstanding_after"]),
        )
        for x in client.get(f"{API}/{liability_id}/payments").json()
    ]


def liability(client, liability_id):
    return client.get(f"{API}/{liability_id}").json()


# -----------------------------
# The past keeps its rate
# -----------------------------
def test_payments_before_the_change_keep_the_old_rate(client, loan):
    add_rate_change(client, loan["id"])
    response = client.post(f"{API}/{loan['id']}/payments", json={"payment_date": "2025-04-05", "amount": "8678.24"})
    assert response.status_code == 200, response.text

    # the statement: every EMI at the rate of its time
    assert ledger(client, loan["id"]) == [
        ("2025-02-05", Decimal("8.5"), Decimal("7083.33"), Decimal("1594.91"), Decimal("998405.09")),
        ("2025-03-05", Decimal("8.5"), Decimal("7072.04"), Decimal("1606.20"), Decimal("996798.89")),
        ("2025-04-05", Decimal("9"), Decimal("7475.99"), Decimal("1202.25"), Decimal("995596.64")),
    ]


def test_without_a_rate_change_editing_the_rate_rewrites_the_past(client, loan, liability_payload):
    # why rate changes exist: the loan rate applies from the start
    client.put(f"{API}/{loan['id']}", json={**liability_payload, "interest_rate": "9"})
    assert ledger(client, loan["id"])[0][1:3] == (Decimal("9"), Decimal("7500.00"))


# -----------------------------
# Keep EMI -> tenure changes
# -----------------------------
def test_rate_hike_keeping_the_emi_extends_the_loan(client, loan):
    before = liability(client, loan["id"])
    data = add_rate_change(client, loan["id"], remarks=" RLLR +0.5% ")

    assert data["effective_date"] == "2025-04-01"
    assert Decimal(data["interest_rate"]) == Decimal("9")
    assert Decimal(data["previous_interest_rate"]) == Decimal("8.5")
    assert data["adjustment"] == "TENURE"
    assert data["emi_amount"] is None
    assert Decimal(data["previous_emi"]) == Decimal(data["new_emi"]) == Decimal("8678.24")
    assert data["remarks"] == "RLLR +0.5%"
    assert data["is_upcoming"] is False

    after = liability(client, loan["id"])
    # the loan is still shown with the terms it was taken with ...
    assert Decimal(after["interest_rate"]) == Decimal("8.5")
    assert after["end_date"] == before["end_date"] == "2045-01-05"
    assert Decimal(after["original_emi"]) == Decimal("8678.24")
    # ... and what applies now
    assert Decimal(after["current_interest_rate"]) == Decimal("9")
    assert Decimal(after["monthly_emi"]) == Decimal("8678.24")
    assert after["rate_changes_count"] == 1
    # +0.5% with the same EMI: 238 EMIs become 265
    assert (before["remaining_emis"], after["remaining_emis"]) == (238, 265)
    assert after["projected_end_date"] == "2047-04-05"
    assert Decimal(after["remaining_interest"]) > Decimal(before["remaining_interest"])
    # nothing paid is recalculated
    assert after["principal_paid"] == before["principal_paid"]
    assert after["interest_paid"] == before["interest_paid"]


def test_schedule_continues_at_the_new_rate(client, loan):
    add_rate_change(client, loan["id"])
    rows = client.get(f"{API}/{loan['id']}/schedule").json()["rows"]

    first = rows[0]
    assert (first["instalment_number"], first["due_date"]) == (3, "2025-04-05")
    assert Decimal(first["interest_rate"]) == Decimal("9")
    assert Decimal(first["interest_amount"]) == Decimal("7475.99")
    assert {Decimal(r["interest_rate"]) for r in rows} == {Decimal("9")}


# -----------------------------
# Revise EMI -> end date stays
# -----------------------------
def test_rate_hike_revising_the_emi_keeps_the_end_date(client, loan):
    data = add_rate_change(client, loan["id"], adjustment="EMI")

    # 996798.89 over the 238 instalments left at 9%
    expected = calculate_emi(Decimal("996798.89"), Decimal("9"), 238)
    assert expected == Decimal("8995.50")
    assert Decimal(data["emi_amount"]) == Decimal(data["new_emi"]) == expected
    assert Decimal(data["previous_emi"]) == Decimal("8678.24")

    after = liability(client, loan["id"])
    assert Decimal(after["monthly_emi"]) == expected
    assert Decimal(after["original_emi"]) == Decimal("8678.24")
    assert after["remaining_emis"] == 238
    assert after["projected_end_date"] == "2045-01-05"


def test_revised_emi_as_per_the_lender_letter(client, loan):
    data = add_rate_change(client, loan["id"], adjustment="EMI", emi_amount="9000")
    assert Decimal(data["emi_amount"]) == Decimal("9000")
    # a little more than needed - the loan ends a little sooner
    assert liability(client, loan["id"])["remaining_emis"] <= 238


def test_record_due_uses_the_emi_in_force_on_each_due_date(client, loan, db_session):
    add_rate_change(client, loan["id"], adjustment="EMI", emi_amount="9000")

    result = record_due(db_session, loan["id"], date(2025, 5, 31))

    assert [(x["payment_date"], x["amount"], x["interest_rate"]) for x in result["payments"]] == [
        (date(2025, 4, 5), Decimal("9000.00"), Decimal("9")),
        (date(2025, 5, 5), Decimal("9000.00"), Decimal("9")),
    ]


def test_tenure_change_keeps_an_earlier_revised_emi(client, loan):
    add_rate_change(client, loan["id"], adjustment="EMI", emi_amount="9000")
    cut = add_rate_change(client, loan["id"], effective_date="2025-08-01", interest_rate="8.25")

    assert Decimal(cut["previous_interest_rate"]) == Decimal("9")
    assert Decimal(cut["previous_emi"]) == Decimal(cut["new_emi"]) == Decimal("9000")

    rows = client.get(rates_url(loan["id"])).json()
    assert [(r["effective_date"], r["interest_rate"], r["previous_interest_rate"]) for r in rows] == [
        ("2025-04-01", "9.000", "8.500"),
        ("2025-08-01", "8.250", "9.000"),
    ]


# -----------------------------
# Upcoming change (announced for a future date)
# -----------------------------
def test_upcoming_change_applies_from_its_due_date_only(client, liability_payload, db_session):
    today = date.today()
    first_emi = today + timedelta(days=5)
    created = client.post(
        API,
        json={**liability_payload, "start_date": (today - timedelta(days=20)).isoformat(), "first_emi_date": first_emi.isoformat()},
    ).json()

    data = add_rate_change(
        client, created["id"],
        effective_date=(first_emi + timedelta(days=1)).isoformat(),
    )
    assert data["is_upcoming"] is True

    after = liability(client, created["id"])
    # still today's rate / EMI
    assert Decimal(after["current_interest_rate"]) == Decimal("8.5")
    rows = client.get(f"{API}/{created['id']}/schedule").json()["rows"]
    assert [Decimal(r["interest_rate"]) for r in rows[:2]] == [Decimal("8.5"), Decimal("9")]


# -----------------------------
# Preview (nothing saved)
# -----------------------------
def test_preview_compares_old_and_new_rate(client, loan, db_session):
    response = client.post(f"{rates_url(loan['id'])}/preview", json={**HIKE, "adjustment": "EMI"})
    assert response.status_code == 200, response.text
    data = response.json()

    assert Decimal(data["outstanding_principal"]) == Decimal("996798.89")
    assert (Decimal(data["previous_interest_rate"]), Decimal(data["interest_rate"])) == (Decimal("8.5"), Decimal("9"))
    assert (Decimal(data["previous_emi"]), Decimal(data["new_emi"])) == (Decimal("8678.24"), Decimal("8995.50"))
    assert (data["remaining_emis_before"], data["remaining_emis_after"]) == (238, 238)
    assert data["end_date_before"] == data["end_date_after"] == "2045-01-05"
    assert Decimal(data["remaining_interest_after"]) > Decimal(data["remaining_interest_before"])

    tenure = client.post(f"{rates_url(loan['id'])}/preview", json=HIKE).json()
    assert (tenure["remaining_emis_after"], tenure["end_date_after"]) == (265, "2047-04-05")

    # nothing saved
    assert client.get(rates_url(loan["id"])).json() == []


def test_preview_of_an_edit_ignores_the_change_itself(client, loan):
    change = add_rate_change(client, loan["id"])
    url = f"{rates_url(loan['id'])}/preview"

    # same date as the change being edited is not a duplicate
    response = client.post(url, params={"change_id": change["id"]}, json={**HIKE, "interest_rate": "9.25"})
    assert response.status_code == 200, response.text
    assert Decimal(response.json()["previous_interest_rate"]) == Decimal("8.5")

    assert client.post(url, json=HIKE).status_code == 400
    assert client.post(url, params={"change_id": str(uuid.uuid4())}, json=HIKE).status_code == 404


def test_no_schedule_only_the_rate_changes(client, db_session):
    borrowed = client.post(
        API,
        json={"name": "Friend", "liability_type": "BORROWED", "principal_amount": "50000", "interest_rate": "6", "start_date": "2025-01-01"},
    ).json()

    data = client.post(f"{rates_url(borrowed['id'])}/preview", json={**HIKE, "interest_rate": "7"}).json()
    assert data["previous_emi"] is None
    assert data["remaining_emis_after"] is None

    assert add_rate_change(client, borrowed["id"], interest_rate="7")["new_emi"] is None
    response = client.post(rates_url(borrowed["id"]), json={**HIKE, "effective_date": "2025-05-01", "adjustment": "EMI"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Liability has no EMI schedule - only the rate can change."


# -----------------------------
# Update / Delete
# -----------------------------
def test_update_rate_change(client, loan):
    change = add_rate_change(client, loan["id"])

    response = client.put(
        f"{rates_url(loan['id'])}/{change['id']}",
        json={**HIKE, "interest_rate": "8.75", "adjustment": "EMI", "remarks": "corrected"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["id"] == change["id"]
    assert Decimal(data["interest_rate"]) == Decimal("8.75")
    assert data["adjustment"] == "EMI"
    assert Decimal(data["emi_amount"]) > Decimal("8678.24")
    assert data["remarks"] == "corrected"

    # back to keeping the EMI - the revised EMI is dropped
    data = client.put(f"{rates_url(loan['id'])}/{change['id']}", json=HIKE).json()
    assert data["emi_amount"] is None
    assert Decimal(liability(client, loan["id"])["monthly_emi"]) == Decimal("8678.24")


def test_delete_rate_change_restores_the_old_rate(client, loan):
    change = add_rate_change(client, loan["id"])
    client.post(f"{API}/{loan['id']}/payments", json={"payment_date": "2025-04-05", "amount": "8678.24"})

    response = client.delete(f"{rates_url(loan['id'])}/{change['id']}")
    assert response.status_code == 200
    assert response.json()["message"] == "Rate change deleted successfully"

    assert ledger(client, loan["id"])[2][1] == Decimal("8.5")
    assert liability(client, loan["id"])["rate_changes_count"] == 0
    assert client.delete(f"{rates_url(loan['id'])}/{change['id']}").status_code == 404


def test_delete_that_would_overpay_the_last_payment_is_rejected(client, liability_payload, db_session):
    created = client.post(
        API,
        json={**liability_payload, "name": "Small", "principal_amount": "20000", "interest_rate": "12", "tenure_months": 2},
    ).json()
    change = add_rate_change(client, created["id"], effective_date="2025-03-01", interest_rate="24")
    # the last EMI clears the loan exactly - with the interest at 24%
    record_due(db_session, created["id"], date(2025, 4, 30))
    assert liability(client, created["id"])["is_fully_paid"] is True

    # back at 12% that payment would repay more principal than is left
    response = client.delete(f"{rates_url(created['id'])}/{change['id']}")
    assert response.status_code == 400
    assert "exceeds the outstanding principal" in response.json()["detail"]
    assert liability(client, created["id"])["rate_changes_count"] == 1


def test_deleting_the_liability_deletes_its_rate_changes(client, loan, db_session):
    add_rate_change(client, loan["id"])
    assert client.delete(f"{API}/{loan['id']}").status_code == 200
    db_session.expire_all()
    assert db_session.query(LiabilityRateChange).count() == 0


# -----------------------------
# Validation
# -----------------------------
def test_rejects_invalid_payloads(client, loan):
    for override in (
        {"effective_date": None},
        {"interest_rate": None},
        {"interest_rate": "-1"},
        {"interest_rate": "100.5"},
        {"adjustment": "BOTH"},
        {"adjustment": "EMI", "emi_amount": "0"},
    ):
        response = client.post(rates_url(loan["id"]), json={**HIKE, **override})
        assert response.status_code == 422, (override, response.text)


def test_emi_is_ignored_when_the_emi_stays(client, loan):
    assert add_rate_change(client, loan["id"], emi_amount="9500")["emi_amount"] is None


@pytest.mark.parametrize(
    "body, message",
    [
        ({"effective_date": "2025-01-10"}, "Effective date must be after the loan start date."),
        ({"effective_date": "2024-12-01"}, "Effective date must be after the loan start date."),
        (
            {"interest_rate": "11"},
            # 996798.89 x 11% / 12 = 9137.32 - more than the EMI
            "The EMI of 8678.24 does not cover the monthly interest of 9137.32 at 11.000% - revise the EMI.",
        ),
        ({"adjustment": "EMI", "emi_amount": "5000"}, "The EMI of 5000.00 does not cover the monthly interest"),
    ],
)
def test_business_rules(client, loan, body, message):
    response = client.post(rates_url(loan["id"]), json={**HIKE, **body})
    assert response.status_code == 400, response.text
    assert response.json()["detail"].startswith(message)


def test_one_change_per_date(client, loan):
    add_rate_change(client, loan["id"])
    response = client.post(rates_url(loan["id"]), json={**HIKE, "interest_rate": "9.1"})
    assert response.status_code == 400
    assert response.json()["detail"] == "A rate change on 2025-04-01 already exists."


def test_flat_rate_loans_have_no_rate_changes(client, liability_payload):
    flat = client.post(API, json={**liability_payload, "name": "Bike", "interest_type": "FLAT", "tenure_months": 24}).json()
    response = client.post(rates_url(flat["id"]), json=HIKE)
    assert response.status_code == 400
    assert response.json()["detail"] == "Rate changes apply to reducing balance loans only."


def test_a_cut_that_would_overpay_later_payments_is_rejected(client, liability_payload, db_session):
    # small loan, the last EMI recorded exactly - a lower rate would leave less
    # interest in it, so more principal than is outstanding
    created = client.post(
        API,
        json={**liability_payload, "name": "Small", "principal_amount": "20000", "interest_rate": "12", "tenure_months": 2},
    ).json()
    record_due(db_session, created["id"], date(2025, 3, 31))

    response = client.post(rates_url(created["id"]), json={**HIKE, "effective_date": "2025-03-01", "interest_rate": "6"})
    assert response.status_code == 400
    assert "exceeds the outstanding principal" in response.json()["detail"]


def test_liability_edit_must_fit_its_rate_changes(client, loan, liability_payload):
    add_rate_change(client, loan["id"])
    url = f"{API}/{loan['id']}"

    response = client.put(url, json={**liability_payload, "interest_type": "FLAT"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Rate changes apply to reducing balance loans only. Delete the rate changes first."

    response = client.put(url, json={**liability_payload, "start_date": "2025-04-01", "first_emi_date": "2025-05-05"})
    assert response.status_code == 400

    # other edits are fine and keep the rate change
    assert client.put(url, json={**liability_payload, "remarks": "updated"}).status_code == 200
    assert liability(client, loan["id"])["rate_changes_count"] == 1


def test_not_found(client, loan, db_session):
    other = Liability(
        name="Other", liability_type="HOME_LOAN", principal_amount=Decimal("1000"), interest_rate=Decimal("9"),
        interest_type="REDUCING", start_date=date(2025, 1, 1), status="ACTIVE", user_id=2,
    )
    db_session.add(other)
    db_session.commit()

    assert client.get(rates_url(other.id)).status_code == 404
    assert client.post(rates_url(other.id), json=HIKE).status_code == 404
    assert client.put(f"{rates_url(loan['id'])}/{uuid.uuid4()}", json=HIKE).status_code == 404


# -----------------------------
# Summary / service
# -----------------------------
def test_summary_average_uses_the_current_rate(client, loan):
    add_rate_change(client, loan["id"])
    assert Decimal(client.get(f"{API}/summary").json()["average_interest_rate"]) == Decimal("9.00")


def test_list_of_changes_marks_upcoming_ones(client, loan, db_session):
    add_rate_change(client, loan["id"])
    rows = LiabilityRateChangeService.get_all(get_model(db_session, loan["id"]), today=date(2025, 3, 15))
    assert rows[0]["is_upcoming"] is True

    data = LiabilityService.map_liability(get_model(db_session, loan["id"]), today=date(2025, 3, 15))
    assert data["current_interest_rate"] == Decimal("8.5")
