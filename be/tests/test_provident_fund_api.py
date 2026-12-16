"""
Provident fund (EPF / PPF) API: accounts, passbook entries, interest of a
year (calculated / edited), statement, summary, interest rates and the
calculator.

Exact amounts are asserted for completed financial years (FY 2023-24,
FY 2024-25) only, so the tests do not depend on today's date.
"""
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.models.investment_account import InvestmentAccount
from app.models.liability import Liability, LiabilityPayment
from app.models.models import Transaction
from app.models.provident_fund import ProvidentFundInterestRate
from app.services.investment_account_service import InvestmentAccountService
from app.services.provident_fund_service import ProvidentFundService
from app.utils.provident_fund_calculator import financial_year_of

API = "/provident-funds"
D = Decimal


# -----------------------------
# Helpers / fixtures
# -----------------------------
def add_rate(db_session, scheme_type, effective_from, rate, user_id=None):
    db_session.add(
        ProvidentFundInterestRate(
            id=uuid.uuid4(),
            scheme_type=scheme_type,
            effective_from=date.fromisoformat(effective_from),
            interest_rate=D(rate),
            user_id=user_id,
        )
    )
    db_session.commit()


@pytest.fixture()
def rates(db_session, seed):
    """Official rates (as seeded by database/provident_fund.sql)."""
    add_rate(db_session, "EPF", "2023-04-01", "8.25")
    add_rate(db_session, "EPF", "2024-04-01", "8.25")
    add_rate(db_session, "PPF", "2020-04-01", "7.1")


@pytest.fixture()
def pf_accounts(db_session, seed):
    epf = InvestmentAccount(id=uuid.uuid4(), name="EPFO", account_type="EPF", provider_name="EPFO", user_id=1)
    ppf = InvestmentAccount(id=uuid.uuid4(), name="SBI PPF", account_type="PPF", provider_name="State Bank of India", user_id=1)
    db_session.add_all([epf, ppf])
    db_session.commit()
    return {"epf": str(epf.id), "ppf": str(ppf.id)}


@pytest.fixture()
def epf_payload(pf_accounts):
    return {
        "investment_account_id": pf_accounts["epf"],
        "scheme_type": "EPF",
        "name": "EPF - Infosys",
        "account_number": "KNBNG00123450000012345",
        "uan": "100200300400",
        "institution_name": "Infosys Ltd",
        "opening_date": "2018-07-02",
        "nominee": "Spouse",
    }


@pytest.fixture()
def ppf_payload(pf_accounts):
    return {
        "investment_account_id": pf_accounts["ppf"],
        "scheme_type": "PPF",
        "name": "SBI PPF",
        "account_number": "PPF-0001",
        "opening_date": "2023-04-01",
    }


def create(client, payload, **overrides):
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def add_entry(client, fund_id, expected=200, **body):
    response = client.post(f"{API}/{fund_id}/entries", json=body)
    assert response.status_code == expected, response.text
    return response.json()


def statement(client, fund_id, **params):
    response = client.get(f"{API}/{fund_id}/statement", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def year_of(data, fy):
    return next(x for x in data["years"] if x["financial_year"] == fy)


@pytest.fixture()
def ppf(client, rates, ppf_payload):
    """PPF: 1,00,000 on 5 Apr 2023 and 50,000 on 4 Apr 2024 at 7.1 %."""
    fund = create(client, ppf_payload)
    add_entry(client, fund["id"], entry_date="2023-04-05", amount="100000")
    add_entry(client, fund["id"], entry_date="2024-04-04", amount="50000")
    return fund


@pytest.fixture()
def epf(client, rates, epf_payload):
    """
    EPF tracked from 1 Apr 2023 (2,00,000) + 4,000 a month in FY 2023-24,
    credited on the 15th, at 8.25 %.
    """
    fund = create(client, epf_payload)
    add_entry(
        client, fund["id"],
        entry_type="OPENING_BALANCE", entry_date="2023-04-01", amount="200000",
        employee_share="120000", employer_share="80000",
    )
    for month in range(12):
        year, number = (2023, 4 + month) if month < 9 else (2024, month - 8)
        add_entry(
            client, fund["id"],
            entry_date=f"{year}-{number:02d}-15",
            wage_month=f"{year if number > 1 else year - 1}-{(number - 2) % 12 + 1:02d}-01",
            employee_share="1800", employer_share="550", vpf_share="1650", pension_share="1250",
        )
    return fund


# -----------------------------
# Accounts
# -----------------------------
def test_create_epf_and_ppf(client, rates, epf_payload, ppf_payload):
    epf = create(client, epf_payload)
    assert (epf["scheme_type"], epf["status"], epf["uan"]) == ("EPF", "ACTIVE", "100200300400")
    assert (epf["account_name"], epf["account_type"]) == ("EPFO", "EPF")
    assert D(epf["balance"]) == D(epf["current_value"]) == D("0")
    assert epf["entries_count"] == 0
    # PPF only values are empty for EPF
    assert epf["maturity_date"] is None and epf["year_deposit_limit"] is None

    ppf = create(client, ppf_payload)
    # bank defaults to the investment account provider
    assert ppf["institution_name"] == "State Bank of India"
    assert ppf["maturity_date"] == "2039-04-01"
    assert D(ppf["year_deposit_limit"]) == D("150000")
    assert ppf["deposits_allowed"] is True
    assert D(ppf["current_interest_rate"]) == D("7.1")


@pytest.mark.parametrize(
    "changes, status",
    [
        ({"scheme_type": "NPS"}, 422),
        ({"name": "  "}, 422),
        ({"uan": "12345"}, 422),
        ({"extension_blocks": 1}, 422),  # EPF has no extension
        ({"opening_date": "2999-01-01"}, 400),
    ],
)
def test_account_validation(client, epf_payload, changes, status):
    assert client.post(API, json={**epf_payload, **changes}).status_code == status


def test_uan_is_for_epf_only(client, ppf_payload):
    response = client.post(API, json={**ppf_payload, "uan": "100200300400"})
    assert response.status_code == 422


def test_investment_account_must_be_the_users(client, seed, epf_payload):
    response = client.post(API, json={**epf_payload, "investment_account_id": seed["other_account_id"]})
    assert response.status_code == 400
    assert response.json()["detail"] == "Investment account not found."


def test_duplicate_name_and_number(client, rates, epf_payload, ppf_payload):
    create(client, epf_payload)

    response = client.post(API, json={**epf_payload, "name": "epf - INFOSYS", "account_number": None})
    assert response.status_code == 400
    assert "already exists" in response.json()["detail"]

    response = client.post(API, json={**epf_payload, "name": "EPF - TCS"})
    assert response.status_code == 400
    assert response.json()["detail"].startswith("Member id")

    # same number under the other scheme is fine
    create(client, ppf_payload, account_number=epf_payload["account_number"])


def test_list_filters_order_and_other_users(client, rates, db_session, epf_payload, ppf_payload):
    epf = create(client, epf_payload)
    ppf = create(client, ppf_payload)
    closed = create(client, ppf_payload, name="Old PPF", account_number="PPF-0002")
    client.put(f"{API}/{closed['id']}/status", json={"status": "CLOSED", "closed_date": "2023-06-01"})

    assert [x["name"] for x in client.get(API).json()] == ["EPF - Infosys", "SBI PPF", "Old PPF"]
    assert [x["id"] for x in client.get(API, params={"scheme_type": "EPF"}).json()] == [epf["id"]]
    assert [x["id"] for x in client.get(API, params={"status": "CLOSED"}).json()] == [closed["id"]]
    assert [x["id"] for x in client.get(API, params={"search": "ppf-0001"}).json()] == [ppf["id"]]
    assert [x["id"] for x in client.get(API, params={"account_id": epf_payload["investment_account_id"]}).json()] == [epf["id"]]

    # another user's fund is not visible
    other = InvestmentAccount(id=uuid.uuid4(), name="Other", account_type="PPF", user_id=2)
    db_session.add(other)
    db_session.commit()
    from app.models.provident_fund import ProvidentFund
    foreign = ProvidentFund(
        id=uuid.uuid4(), investment_account_id=other.id, scheme_type="PPF", name="Theirs",
        opening_date=date(2020, 1, 1), status="ACTIVE", user_id=2,
    )
    db_session.add(foreign)
    db_session.commit()
    assert len(client.get(API).json()) == 3
    assert client.get(f"{API}/{foreign.id}").status_code == 404
    assert client.get(f"{API}/{foreign.id}/entries").status_code == 404
    assert client.delete(f"{API}/{foreign.id}").status_code == 404


def test_update_account(client, epf, epf_payload):
    response = client.put(f"{API}/{epf['id']}", json={**epf_payload, "name": "EPF - Infosys (old)", "branch": "Bengaluru"})
    assert response.status_code == 200, response.text
    assert (response.json()["name"], response.json()["branch"]) == ("EPF - Infosys (old)", "Bengaluru")
    # the passbook is untouched
    assert response.json()["entries_count"] == 13

    assert client.put(f"{API}/{uuid.uuid4()}", json=epf_payload).status_code == 404


def test_update_cannot_break_the_passbook(client, epf, epf_payload, pf_accounts):
    response = client.put(f"{API}/{epf['id']}", json={**epf_payload, "scheme_type": "PPF", "uan": None})
    assert response.status_code == 400
    assert "scheme cannot be changed" in response.json()["detail"]

    response = client.put(f"{API}/{epf['id']}", json={**epf_payload, "opening_date": "2023-05-01"})
    assert response.status_code == 400
    assert "opening date" in response.json()["detail"]


def test_status_inactive_closed_and_reopen(client, ppf):
    response = client.put(f"{API}/{ppf['id']}/status", json={"status": "INACTIVE"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "INACTIVE"
    assert response.json()["deposits_allowed"] is False

    # cannot close before the last entry
    response = client.put(f"{API}/{ppf['id']}/status", json={"status": "CLOSED", "closed_date": "2024-04-01"})
    assert response.status_code == 400

    # closed without an amount: the value on the closing date (FY 2024-25 credited)
    response = client.put(f"{API}/{ppf['id']}/status", json={"status": "CLOSED", "closed_date": "2025-03-31", "remarks": "Closed"})
    assert response.status_code == 200, response.text
    closed = response.json()
    assert (closed["status"], closed["closed_date"], closed["remarks"]) == ("CLOSED", "2025-03-31", "Closed")
    assert D(closed["closed_amount"]) == D("168254.10")
    # values of a closed account are as of its closing date
    assert D(closed["current_value"]) == D("168254.10")

    # a closed account takes no entries
    response = client.post(f"{API}/{ppf['id']}/entries", json={"entry_date": "2025-03-01", "amount": "100"})
    assert response.status_code == 400
    assert "closed" in response.json()["detail"]

    reopened = client.put(f"{API}/{ppf['id']}/status", json={"status": "ACTIVE"}).json()
    assert (reopened["status"], reopened["closed_date"], reopened["closed_amount"]) == ("ACTIVE", None, None)


def test_close_with_the_amount_received(client, ppf):
    response = client.put(f"{API}/{ppf['id']}/status", json={"status": "CLOSED", "closed_date": "2025-03-31", "closed_amount": "168000"})
    assert D(response.json()["closed_amount"]) == D("168000")
    response = client.put(f"{API}/{ppf['id']}/status", json={"status": "MATURED"})
    assert response.status_code == 422


def test_delete_removes_entries_and_keeps_transactions(client, ppf, db_session, seed):
    txn = Transaction(txn_date=date(2024, 6, 1), description="PPF DEPOSIT", amount=D("-1000"), account_id=1, user_id=1)
    db_session.add(txn)
    db_session.commit()
    add_entry(client, ppf["id"], entry_date="2024-06-01", amount="1000", transaction_id=txn.id)

    assert client.delete(f"{API}/{ppf['id']}").status_code == 200
    assert client.get(f"{API}/{ppf['id']}").status_code == 404
    from app.models.provident_fund import ProvidentFundEntry
    assert db_session.query(ProvidentFundEntry).count() == 0
    assert db_session.get(Transaction, txn.id) is not None
    assert client.delete(f"{API}/{ppf['id']}").status_code == 404


def test_investment_account_with_funds_cannot_be_deleted(client, ppf, db_session, pf_accounts):
    with pytest.raises(Exception) as error:
        InvestmentAccountService.delete(db_session, uuid.UUID(pf_accounts["ppf"]), 1)
    assert error.value.status_code == 400
    assert "used by 1 provident fund" in error.value.detail

    # an unused account is deleted as before
    assert InvestmentAccountService.delete(db_session, uuid.UUID(pf_accounts["epf"]), 1) is True


# -----------------------------
# Entries
# -----------------------------
def test_epf_contribution_with_split(client, epf):
    entries = client.get(f"{API}/{epf['id']}/entries").json()
    assert len(entries) == 13
    first = entries[1]
    # amount = employee + employer + VPF; EPS is not part of it
    assert D(first["amount"]) == D("4000")
    assert (D(first["employee_share"]), D(first["employer_share"]), D(first["vpf_share"]), D(first["pension_share"])) == (
        D("1800"), D("550"), D("1650"), D("1250"),
    )
    assert (first["wage_month"], first["financial_year"], first["financial_year_label"]) == ("2023-03-01", 2023, "FY 2023-24")
    assert D(first["balance_after"]) == D("204000")
    assert D(entries[-1]["balance_after"]) == D("248000")

    data = client.get(f"{API}/{epf['id']}").json()
    assert D(data["opening_balance"]) == D("200000")
    assert D(data["total_contributions"]) == D("48000")
    # split of the contributions
    assert (D(data["employee_share"]), D(data["employer_share"]), D(data["vpf_share"])) == (D("21600"), D("6600"), D("19800"))
    assert D(data["pension_share"]) == D("15000")
    assert data["last_contribution_date"] == "2024-03-15"


def test_wage_month_is_stored_as_the_first_of_the_month(client, epf):
    entry = add_entry(client, epf["id"], entry_date="2024-04-15", amount="4000", wage_month="2024-03-20")
    assert entry["wage_month"] == "2024-03-01"


@pytest.mark.parametrize(
    "body",
    [
        {"entry_date": "2024-05-01"},  # no amount
        {"entry_date": "2024-05-01", "amount": "0"},
        {"entry_date": "2024-05-01", "amount": "4000", "employee_share": "1800"},  # shares do not add up
        {"entry_date": "2024-05-01", "amount": "100", "entry_type": "BONUS"},
        {"entry_date": "2024-05-01", "amount": "100", "entry_type": "INTEREST"},  # no interest_fy
        {"entry_date": "2024-05-01", "amount": "100", "interest_fy": 2024},
        {"entry_date": "2024-05-01", "amount": "100", "entry_type": "WITHDRAWAL", "wage_month": "2024-04-01"},
    ],
)
def test_entry_body_validation(client, epf, body):
    add_entry(client, epf["id"], expected=422, **body)


@pytest.mark.parametrize(
    "body, message",
    [
        ({"entry_date": "2018-07-01", "amount": "100"}, "opening date"),
        ({"entry_date": "2999-01-01", "amount": "100"}, "future"),
        ({"entry_date": "2023-03-31", "amount": "100"}, "opening balance"),
        ({"entry_date": "2024-05-01", "amount": "100", "entry_type": "OPENING_BALANCE"}, "already recorded"),
        ({"entry_date": "2018-03-31", "amount": "100", "entry_type": "INTEREST", "interest_fy": 2017}, "opening date"),
        ({"entry_date": "2024-03-31", "amount": "100", "entry_type": "INTEREST", "interest_fy": 2017}, "before the account was opened"),
        ({"entry_date": "2024-03-31", "amount": "100", "entry_type": "INTEREST", "interest_fy": 2100}, "not started"),
        ({"entry_date": "2024-03-31", "amount": "100", "entry_type": "INTEREST", "interest_fy": 2024}, "before the year starts"),
    ],
)
def test_entry_rules(client, epf, body, message):
    response = client.post(f"{API}/{epf['id']}/entries", json=body)
    assert response.status_code == 400, response.text
    assert message in response.json()["detail"]


def test_opening_balance_must_be_the_first_entry(client, ppf):
    response = client.post(
        f"{API}/{ppf['id']}/entries",
        json={"entry_date": "2023-06-01", "amount": "1000", "entry_type": "OPENING_BALANCE"},
    )
    assert response.status_code == 400
    assert "first entry" in response.json()["detail"]


def test_epf_fields_are_refused_on_ppf(client, ppf):
    response = client.post(
        f"{API}/{ppf['id']}/entries",
        json={"entry_date": "2024-05-01", "amount": "1000", "employee_share": "1000"},
    )
    assert response.status_code == 400
    assert "EPF accounts only" in response.json()["detail"]


def test_one_interest_entry_per_year(client, epf):
    add_entry(client, epf["id"], entry_type="INTEREST", entry_date="2024-03-31", amount="18000", interest_fy=2023)
    response = client.post(
        f"{API}/{epf['id']}/entries",
        json={"entry_type": "INTEREST", "entry_date": "2024-08-01", "amount": "18000", "interest_fy": 2023},
    )
    assert response.status_code == 400
    assert "already recorded" in response.json()["detail"]


def test_ppf_limit_is_only_a_warning(client, ppf):
    entry = add_entry(client, ppf["id"], entry_date="2024-12-01", amount="110000")
    [warning] = entry["warnings"]
    assert (warning["code"], warning["financial_year"], D(warning["amount"])) == ("PPF_LIMIT_EXCEEDED", 2024, D("10000"))
    assert "₹1,60,000.00" in warning["message"]

    data = client.get(f"{API}/{ppf['id']}").json()
    assert [x["code"] for x in data["warnings"] if x["financial_year"] == 2024] == ["PPF_LIMIT_EXCEEDED"]
    # the deposit is kept
    assert D(data["total_contributions"]) == D("260000")


def test_update_and_delete_entry(client, ppf):
    entries = client.get(f"{API}/{ppf['id']}/entries").json()
    second = entries[1]

    response = client.put(
        f"{API}/{ppf['id']}/entries/{second['id']}",
        json={"entry_date": "2024-04-04", "amount": "60000", "remarks": "Increased"},
    )
    assert response.status_code == 200, response.text
    assert (D(response.json()["amount"]), response.json()["remarks"]) == (D("60000"), "Increased")
    # 1,07,100 after FY 2023-24 interest + 60,000
    assert D(response.json()["balance_after"]) == D("167100")

    assert client.put(f"{API}/{ppf['id']}/entries/{uuid.uuid4()}", json={"entry_date": "2024-04-04", "amount": "1"}).status_code == 404
    assert client.delete(f"{API}/{ppf['id']}/entries/{second['id']}").status_code == 200
    assert client.delete(f"{API}/{ppf['id']}/entries/{second['id']}").status_code == 404
    assert len(client.get(f"{API}/{ppf['id']}/entries").json()) == 1


# -----------------------------
# Bank transaction link
# -----------------------------
def add_txn(db_session, amount, on=date(2024, 6, 1)):
    txn = Transaction(txn_date=on, description="PPF", amount=D(amount), account_id=1, user_id=1)
    db_session.add(txn)
    db_session.commit()
    return txn


def test_ppf_deposit_and_withdrawal_link_to_bank_transactions(client, ppf, db_session):
    debit = add_txn(db_session, "-5000")
    credit = add_txn(db_session, "20000", date(2024, 7, 1))

    deposit = add_entry(client, ppf["id"], entry_date="2024-06-01", amount="5000", transaction_id=debit.id)
    assert (deposit["transaction_id"], deposit["account_name"], D(deposit["transaction_amount"])) == (debit.id, "HDFC Savings", D("-5000"))

    withdrawal = add_entry(client, ppf["id"], entry_type="WITHDRAWAL", entry_date="2024-07-01", amount="20000", transaction_id=credit.id)
    assert withdrawal["transaction_id"] == credit.id

    # a transaction pays one entry only
    response = client.post(f"{API}/{ppf['id']}/entries", json={"entry_date": "2024-06-02", "amount": "5000", "transaction_id": debit.id})
    assert response.status_code == 400
    assert "already linked" in response.json()["detail"]

    # editing the entry keeps its own link
    response = client.put(
        f"{API}/{ppf['id']}/entries/{deposit['id']}",
        json={"entry_date": "2024-06-01", "amount": "5000", "transaction_id": debit.id, "remarks": "June"},
    )
    assert response.status_code == 200, response.text
    # (deleting the transaction clears the link - ON DELETE SET NULL, checked
    # on PostgreSQL in test_provident_fund_db_script.py)


@pytest.mark.parametrize(
    "entry_type, amount, message",
    [
        ("CONTRIBUTION", "5000", "money out"),
        ("WITHDRAWAL", "-5000", "money in"),
        ("TRANSFER_IN", "5000", "Only contributions and withdrawals"),
    ],
)
def test_transaction_direction(client, ppf, db_session, entry_type, amount, message):
    txn = add_txn(db_session, amount)
    response = client.post(
        f"{API}/{ppf['id']}/entries",
        json={"entry_type": entry_type, "entry_date": "2024-06-01", "amount": "5000", "transaction_id": txn.id},
    )
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_epf_contributions_have_no_bank_transaction(client, epf, db_session):
    txn = add_txn(db_session, "-4000")
    response = client.post(f"{API}/{epf['id']}/entries", json={"entry_date": "2024-06-01", "amount": "4000", "transaction_id": txn.id})
    assert response.status_code == 400
    assert "deducted from the salary" in response.json()["detail"]


def test_transaction_of_a_loan_payment_cannot_be_linked(client, ppf, db_session):
    txn = add_txn(db_session, "-5000")
    loan = Liability(id=uuid.uuid4(), name="Loan", liability_type="OTHER", principal_amount=D("10000"), start_date=date(2024, 1, 1), user_id=1)
    db_session.add(loan)
    db_session.flush()
    db_session.add(LiabilityPayment(id=uuid.uuid4(), liability_id=loan.id, payment_date=date(2024, 6, 1), amount=D("5000"), transaction_id=txn.id, user_id=1))
    db_session.commit()

    response = client.post(f"{API}/{ppf['id']}/entries", json={"entry_date": "2024-06-01", "amount": "5000", "transaction_id": txn.id})
    assert response.status_code == 400
    assert "liability payment" in response.json()["detail"]


def test_unknown_transaction(client, ppf):
    response = client.post(f"{API}/{ppf['id']}/entries", json={"entry_date": "2024-06-01", "amount": "5000", "transaction_id": 9999})
    assert response.status_code == 400
    assert response.json()["detail"] == "Transaction not found."


# -----------------------------
# Statement / calculated interest
# -----------------------------
def test_ppf_statement(client, ppf):
    data = statement(client, ppf["id"])
    first, second = year_of(data, 2023), year_of(data, 2024)

    # deposited by the 5th - 12 months at 7.1 %
    assert (first["label"], D(first["contributions"]), D(first["interest"]), first["interest_source"]) == (
        "FY 2023-24", D("100000"), D("7100.00"), "CALCULATED",
    )
    assert D(first["closing_balance"]) == D("107100.00")
    assert (first["deposit_limit_exceeded"], first["minimum_met"]) == (False, True)
    assert len(first["months"]) == 12
    assert first["months"][0]["label"] == "Apr 2023"

    # (1,07,100 + 50,000) x 7.1 %
    assert D(second["opening_balance"]) == D("107100.00")
    assert D(second["interest"]) == D("11154.10")
    assert D(second["closing_balance"]) == D("168254.10")
    assert data["provident_fund"]["id"] == ppf["id"]

    # one year only
    only = statement(client, ppf["id"], financial_year=2024)
    assert [x["financial_year"] for x in only["years"]] == [2024]
    assert client.get(f"{API}/{uuid.uuid4()}/statement").status_code == 404


def test_epf_statement(client, epf):
    first = year_of(statement(client, epf["id"]), 2023)
    # 2,00,000 x 8.25 % + 4,000 a month, each from the next month: 4,000 x 0.006875 x 66
    assert D(first["interest"]) == D("18315.00")
    assert D(first["closing_balance"]) == D("266315.00")
    assert (D(first["employee_share"]), D(first["pension_share"])) == (D("21600"), D("15000"))
    assert first["rate_is_provisional"] is False


def test_edit_the_interest_of_a_year_and_go_back_to_calculated(client, epf):
    url = f"{API}/{epf['id']}/interest/2023"

    response = client.put(url, json={"amount": "18000", "remarks": "As per passbook"})
    assert response.status_code == 200, response.text
    entry = response.json()
    # dated 31 March of the year by default
    assert (entry["entry_type"], entry["interest_fy"], entry["interest_fy_label"], entry["entry_date"]) == (
        "INTEREST", 2023, "FY 2023-24", "2024-03-31",
    )

    data = statement(client, epf["id"])
    first = year_of(data, 2023)
    assert (D(first["interest"]), first["interest_source"], D(first["calculated_interest"])) == (
        D("18000.00"), "ACTUAL", D("18315.00"),
    )
    assert first["interest_entry_id"] == entry["id"]
    assert D(first["closing_balance"]) == D("266000.00")
    # next year earns on the edited balance
    assert D(year_of(data, 2024)["interest"]) == D("21945.00")

    # editing again changes the same entry
    response = client.put(url, json={"amount": "18100", "entry_date": "2024-08-20"})
    assert response.json()["id"] == entry["id"]
    interest_entries = [x for x in client.get(f"{API}/{epf['id']}/entries").json() if x["entry_type"] == "INTEREST"]
    assert len(interest_entries) == 1

    # back to the calculated interest
    assert client.delete(url).status_code == 200
    data = statement(client, epf["id"])
    assert (D(year_of(data, 2023)["interest"]), year_of(data, 2023)["interest_source"]) == (D("18315.00"), "CALCULATED")
    assert D(year_of(data, 2024)["interest"]) == D("21970.99")
    assert client.delete(url).status_code == 404


def test_interest_edit_validation(client, epf, ppf):
    assert client.put(f"{API}/{epf['id']}/interest/2999", json={"amount": "1"}).status_code == 422
    assert client.put(f"{API}/{epf['id']}/interest/2023", json={"amount": "0"}).status_code == 422
    assert client.put(f"{API}/{epf['id']}/interest/2023", json={"amount": "100", "employee_share": "10"}).status_code == 422
    # shares are EPF only
    response = client.put(f"{API}/{ppf['id']}/interest/2023", json={"amount": "100", "employee_share": "60", "employer_share": "40"})
    assert response.status_code == 400


def test_current_year_interest_is_accrued(db_session, ppf):
    fund = ProvidentFundService.get_mapped(db_session, uuid.UUID(ppf["id"]), 1, today=date(2024, 11, 15))
    # 1,57,100 x 7.1 % / 12 x 7 months (April - October)
    assert fund["accrued_interest"] == D("6506.56")
    assert fund["balance"] == D("157100.00")
    assert fund["current_value"] == D("163606.56")
    assert fund["interest_earned"] == D("13606.56")
    assert fund["invested_amount"] == D("150000.00")
    assert (fund["current_financial_year"], fund["current_financial_year_label"]) == (2024, "FY 2024-25")
    assert fund["current_year_contributions"] == D("50000.00")
    assert fund["year_deposit_remaining"] == D("100000.00")
    assert fund["year_minimum_met"] is True


def test_own_interest_rate_changes_the_calculation(client, epf):
    response = client.post(f"{API}/interest-rates", json={"scheme_type": "EPF", "effective_from": "2023-04-01", "interest_rate": "8.5"})
    assert response.status_code == 200, response.text
    first = year_of(statement(client, epf["id"]), 2023)
    # 2,00,000 x 8.5 % + 4,000 x 8.5 / 1200 x 66
    assert D(first["interest"]) == D("18870.00")


# -----------------------------
# Summary
# -----------------------------
def test_summary(client, epf, ppf):
    today = date.today()
    # a deposit this financial year
    add_entry(client, ppf["id"], entry_date=today.isoformat(), amount="40000")

    summary = client.get(f"{API}/summary").json()
    funds = client.get(API).json()

    assert (summary["total_count"], summary["active_count"], summary["epf_count"], summary["ppf_count"]) == (2, 2, 1, 1)
    assert D(summary["total_current_value"]) == sum(D(x["current_value"]) for x in funds)
    assert D(summary["epf_value"]) + D(summary["ppf_value"]) == D(summary["total_current_value"])
    assert D(summary["total_pension_share"]) == D("15000")
    assert summary["current_financial_year"] == financial_year_of(today)
    assert D(summary["ppf_current_year_deposits"]) == D("40000")
    assert D(summary["ppf_year_deposit_remaining"]) == D("110000")

    only_epf = client.get(f"{API}/summary", params={"scheme_type": "EPF"}).json()
    assert (only_epf["total_count"], only_epf["ppf_count"]) == (1, 0)


def test_summary_without_funds(client, seed):
    summary = client.get(f"{API}/summary").json()
    assert summary["total_count"] == 0
    assert D(summary["total_current_value"]) == D("0")
    assert D(summary["ppf_year_deposit_remaining"]) == D("150000")


# -----------------------------
# Interest rates
# -----------------------------
def test_interest_rates_official_and_own(client, rates, db_session):
    rows = client.get(f"{API}/interest-rates", params={"scheme_type": "EPF"}).json()
    assert [(x["effective_from"], x["source"], x["is_editable"]) for x in rows] == [
        ("2024-04-01", "OFFICIAL", False),
        ("2023-04-01", "OFFICIAL", False),
    ]

    own = client.post(f"{API}/interest-rates", json={"scheme_type": "EPF", "effective_from": "2024-04-01", "interest_rate": "8.3", "remarks": "Mine"})
    assert own.status_code == 200, own.text
    assert (own.json()["source"], D(own.json()["official_rate"]), own.json()["is_editable"]) == ("USER", D("8.25"), True)

    rows = client.get(f"{API}/interest-rates", params={"scheme_type": "EPF"}).json()
    assert [(x["effective_from"], D(x["interest_rate"]), x["source"]) for x in rows] == [
        ("2024-04-01", D("8.3"), "USER"),
        ("2023-04-01", D("8.25"), "OFFICIAL"),
    ]
    # both schemes when not filtered
    assert {x["scheme_type"] for x in client.get(f"{API}/interest-rates").json()} == {"EPF", "PPF"}

    # one own rate per date
    duplicate = client.post(f"{API}/interest-rates", json={"scheme_type": "EPF", "effective_from": "2024-04-01", "interest_rate": "8.4"})
    assert duplicate.status_code == 400

    updated = client.put(f"{API}/interest-rates/{own.json()['id']}", json={"scheme_type": "EPF", "effective_from": "2024-04-01", "interest_rate": "8.35"})
    assert updated.status_code == 200, updated.text
    assert D(updated.json()["interest_rate"]) == D("8.35")

    assert client.delete(f"{API}/interest-rates/{own.json()['id']}").status_code == 200
    assert client.delete(f"{API}/interest-rates/{own.json()['id']}").status_code == 404
    assert client.put(f"{API}/interest-rates/{uuid.uuid4()}", json={"scheme_type": "EPF", "effective_from": "2024-04-01", "interest_rate": "8"}).status_code == 404


def test_official_rates_cannot_be_changed(client, rates):
    official = client.get(f"{API}/interest-rates", params={"scheme_type": "PPF"}).json()[0]
    response = client.put(f"{API}/interest-rates/{official['id']}", json={"scheme_type": "PPF", "effective_from": "2020-04-01", "interest_rate": "8"})
    assert response.status_code == 400
    assert "Official rates cannot be changed" in response.json()["detail"]
    assert client.delete(f"{API}/interest-rates/{official['id']}").status_code == 400


def test_other_users_rates_are_not_visible(client, rates, db_session):
    add_rate(db_session, "EPF", "2022-04-01", "9.99", user_id=2)
    rows = client.get(f"{API}/interest-rates", params={"scheme_type": "EPF"}).json()
    assert "2022-04-01" not in [x["effective_from"] for x in rows]
    theirs = db_session.query(ProvidentFundInterestRate).filter_by(user_id=2).one()
    assert client.delete(f"{API}/interest-rates/{theirs.id}").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"scheme_type": "EPF", "effective_from": "2024-07-01", "interest_rate": "8"},
        {"scheme_type": "PPF", "effective_from": "2024-05-01", "interest_rate": "7"},
        {"scheme_type": "PPF", "effective_from": "2024-04-02", "interest_rate": "7"},
        {"scheme_type": "PPF", "effective_from": "2024-04-01", "interest_rate": "101"},
        {"scheme_type": "NPS", "effective_from": "2024-04-01", "interest_rate": "7"},
    ],
)
def test_rate_validation(client, seed, body):
    assert client.post(f"{API}/interest-rates", json=body).status_code == 422


# -----------------------------
# Calculator
# -----------------------------
def test_calculate_ppf_maturity(client, rates):
    response = client.post(f"{API}/calculate", json={
        "scheme_type": "PPF", "start_financial_year": 2020, "contribution_amount": "150000",
    })
    assert response.status_code == 200, response.text
    data = response.json()
    # yearly by default, the rate in force today (7.1 %), 15 years
    assert (data["contribution_frequency"], D(data["interest_rate"]), len(data["years"])) == ("YEARLY", D("7.1"), 15)
    assert D("4068209") <= D(data["maturity_amount"]) < D("4068210")
    assert data["end_date"] == "2035-03-31"
    assert data["warnings"] == []


def test_calculate_epf_monthly_with_hikes(client, rates):
    data = client.post(f"{API}/calculate", json={
        "scheme_type": "EPF", "start_financial_year": 2024, "years": 2, "interest_rate": "8.25",
        "contribution_amount": "10000", "opening_balance": "100000", "annual_increase_percentage": "10",
    }).json()
    assert data["contribution_frequency"] == "MONTHLY"
    assert D(data["total_contributions"]) == D("252000")
    assert D(data["years"][0]["interest"]) == D("12787.50")


def test_calculate_warns_above_the_ppf_limit(client, rates):
    data = client.post(f"{API}/calculate", json={
        "scheme_type": "PPF", "start_financial_year": 2024, "years": 1, "contribution_amount": "200000",
    }).json()
    assert [(x["code"], D(x["amount"])) for x in data["warnings"]] == [("PPF_LIMIT_EXCEEDED", D("50000"))]


@pytest.mark.parametrize(
    "body",
    [
        {"scheme_type": "PPF", "contribution_frequency": "WEEKLY"},
        {"scheme_type": "PPF", "years": 0},
        {"scheme_type": "PPF", "years": 61},
        {"scheme_type": "PPF", "contribution_amount": "-1"},
    ],
)
def test_calculate_validation(client, seed, body):
    assert client.post(f"{API}/calculate", json=body).status_code == 422
