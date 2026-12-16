"""
Investment master API with the market data:
  GET /investments/search     server side filter / sort / page
  GET /investments/lookup     search as you type (holding form)
  GET /investments/filters    values to filter on
  GET /investments/{id}/prices    price chart
  PUT /investments/{id}/price     price entered by hand
and the masters kept up to date by the lists (details locked, exchange
of the price).
"""
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models.investment_master import InvestmentMaster
from app.models.market_data import InvestmentPriceHistory

API = "/investments"
D = Decimal


def add_master(db_session, investment_type, code, name, user_id=None, **values):
    master = InvestmentMaster(
        id=uuid.uuid4(), investment_type=investment_type, code=code, name=name,
        user_id=user_id, is_active=values.pop("is_active", True), currency="INR", **values,
    )
    db_session.add(master)
    db_session.commit()
    return master


def add_prices(db_session, master, market, *prices, source=None):
    for day, close in prices:
        db_session.add(InvestmentPriceHistory(
            investment_id=master.id, market=market, price_date=day, close=D(close), source=source or ("AMFI" if market == "NAV" else market),
        ))
    db_session.commit()


@pytest.fixture()
def catalog(seed, db_session):
    """A few funds / stocks of the lists, private and other users' masters."""
    masters = {
        "ppfas": add_master(
            db_session, "MF", "122639", "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
            amc_name="PPFAS Mutual Fund", category="Equity Scheme - Flexi Cap Fund", isin="INF879O01027",
            amfi_code="122639", plan_type="DIRECT", option_type="GROWTH", data_source="AMFI",
            last_price=D("85.1234"), last_price_date=date(2025, 6, 13), previous_close=D("84.9"), price_source="AMFI",
        ),
        "sbi": add_master(
            db_session, "MF", "119598", "SBI Blue Chip Fund - Direct Plan - Growth",
            amc_name="SBI Mutual Fund", category="Equity Scheme - Large Cap Fund", amfi_code="119598",
            plan_type="DIRECT", option_type="GROWTH", data_source="AMFI",
            last_price=D("95.6"), last_price_date=date(2025, 6, 13), price_source="AMFI",
        ),
        "tcs": add_master(
            db_session, "STOCK", "TCS", "Tata Consultancy Services Limited", isin="INE467B01029",
            exchange="NSE", nse_symbol="TCS", bse_code="532540", sector="Information Technology", data_source="NSE",
            last_price=D("3450.55"), last_price_date=date(2025, 6, 13), previous_close=D("3420.1"), price_source="NSE",
        ),
        "infy": add_master(
            db_session, "STOCK", "INFY", "Infosys Limited", isin="INE009A01021", exchange="NSE",
            nse_symbol="INFY", sector="Information Technology", data_source="NSE",
        ),
        "bse_only": add_master(
            db_session, "STOCK", "512345", "BSE Only Ltd", isin="INE123X01010", exchange="BSE",
            bse_code="512345", data_source="BSE", is_active=False,
        ),
        "gold": add_master(db_session, "GOLD", "GOLD24K", "24K Coins", user_id=1, category="Physical"),
        "mine": add_master(db_session, "MF", "MYFUND", "My Unlisted Fund", user_id=1, amc_name="Local AMC"),
        "other_user": add_master(db_session, "MF", "OTHER", "Other Users Fund", user_id=2, amc_name="Other AMC"),
    }
    return masters


def search(client, **params):
    response = client.get(f"{API}/search", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def names(body):
    return [item["name"] for item in body["items"]]


# -----------------------------
# Search (server side)
# -----------------------------
def test_first_page_sorted_by_name(client, catalog):
    body = search(client, page_size=3)
    assert (body["total"], body["page"], body["page_size"], body["total_pages"]) == (7, 1, 3, 3)
    assert names(body) == ["24K Coins", "BSE Only Ltd", "Infosys Limited"]
    assert names(search(client, page_size=3, page=3)) == ["Tata Consultancy Services Limited"]


def test_other_users_masters_are_never_listed(client, catalog):
    assert "Other Users Fund" not in names(search(client, page_size=100))


@pytest.mark.parametrize(
    "params, expected",
    [
        ({"investment_type": "STOCK"}, ["BSE Only Ltd", "Infosys Limited", "Tata Consultancy Services Limited"]),
        ({"category": "Equity Scheme - Large Cap Fund"}, ["SBI Blue Chip Fund - Direct Plan - Growth"]),
        ({"amc_name": "PPFAS Mutual Fund"}, ["Parag Parikh Flexi Cap Fund - Direct Plan - Growth"]),
        ({"exchange": "BSE"}, ["BSE Only Ltd"]),
        ({"sector": "Information Technology"}, ["Infosys Limited", "Tata Consultancy Services Limited"]),
        ({"data_source": "MANUAL"}, ["24K Coins", "My Unlisted Fund"]),
        ({"plan_type": "DIRECT", "option_type": "GROWTH"}, ["Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "SBI Blue Chip Fund - Direct Plan - Growth"]),
        ({"is_active": "false"}, ["BSE Only Ltd"]),
        ({"has_price": "true"}, ["Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "SBI Blue Chip Fund - Direct Plan - Growth", "Tata Consultancy Services Limited"]),
        ({"has_price": "false", "investment_type": "STOCK"}, ["BSE Only Ltd", "Infosys Limited"]),
    ],
)
def test_filters(client, catalog, params, expected):
    assert names(search(client, **params)) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("flexi", ["Parag Parikh Flexi Cap Fund - Direct Plan - Growth"]),
        ("ppfas", ["Parag Parikh Flexi Cap Fund - Direct Plan - Growth"]),
        ("INF879O01027", ["Parag Parikh Flexi Cap Fund - Direct Plan - Growth"]),
        ("119598", ["SBI Blue Chip Fund - Direct Plan - Growth"]),
        ("532540", ["Tata Consultancy Services Limited"]),
        ("infy", ["Infosys Limited"]),
        ("  ", ["24K Coins", "BSE Only Ltd"]),
    ],
)
def test_search_text(client, catalog, text, expected):
    body = search(client, search=text, page_size=2)
    assert names(body) == expected


def test_sorting(client, catalog):
    by_price = search(client, sort_by="last_price", sort_order="desc", page_size=4)
    # no price last
    assert names(by_price)[:3] == [
        "Tata Consultancy Services Limited",
        "SBI Blue Chip Fund - Direct Plan - Growth",
        "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
    ]
    assert names(search(client, sort_by="code", investment_type="STOCK")) == ["BSE Only Ltd", "Infosys Limited", "Tata Consultancy Services Limited"]


@pytest.mark.parametrize(
    "params",
    [{"page": 0}, {"page_size": 0}, {"page_size": 101}, {"sort_by": "password"}, {"sort_order": "up"}],
)
def test_search_checks(client, catalog, params):
    assert client.get(f"{API}/search", params=params).status_code == 422


def test_search_items_have_the_day_change(client, catalog):
    tcs = search(client, search="TCS")["items"][0]
    assert (tcs["nse_symbol"], tcs["bse_code"], tcs["data_source"]) == ("TCS", "532540", "NSE")
    assert D(tcs["day_change"]) == D("30.45")
    assert D(tcs["day_change_percentage"]) == D("0.89")
    infy = search(client, search="INFY")["items"][0]
    assert (infy["day_change"], infy["day_change_percentage"]) == (None, None)


def test_empty_page(client, seed):
    assert search(client) == {"items": [], "total": 0, "page": 1, "page_size": 20, "total_pages": 0}


def test_old_list_still_works(client, catalog):
    """GET /investments (every master) stays for the current screens."""
    response = client.get(API)
    assert response.status_code == 200
    assert len(response.json()) == 7


# -----------------------------
# Lookup (search as you type)
# -----------------------------
def lookup(client, q, **params):
    response = client.get(f"{API}/lookup", params={"q": q, **params})
    assert response.status_code == 200, response.text
    return [item["name"] for item in response.json()]


def test_exact_code_first_then_names_starting_with_it(client, catalog, db_session):
    add_master(db_session, "STOCK", "TCSX", "TCS Extra Ltd", nse_symbol="TCSX", data_source="NSE")
    add_master(db_session, "STOCK", "ABC", "Allied TCS Holdings", nse_symbol="ABC", data_source="NSE")

    assert lookup(client, "tcs") == ["Tata Consultancy Services Limited", "TCS Extra Ltd", "Allied TCS Holdings"]


def test_lookup_active_only_with_type_and_limit(client, catalog):
    assert lookup(client, "ltd") == []  # BSE Only Ltd is inactive
    assert lookup(client, "fund", investment_type="MF") == [
        "My Unlisted Fund",
        "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
        "SBI Blue Chip Fund - Direct Plan - Growth",
    ]
    assert len(lookup(client, "fund", limit=1)) == 1


def test_lookup_item(client, catalog):
    [item] = client.get(f"{API}/lookup", params={"q": "122639"}).json()
    assert (item["code"], item["amc_name"], item["plan_type"], item["last_price"]) == ("122639", "PPFAS Mutual Fund", "DIRECT", "85.123400")
    assert item["last_price_date"] == "2025-06-13"
    [stock] = client.get(f"{API}/lookup", params={"q": "532540"}).json()
    assert (stock["sector"], stock["exchange"], stock["nse_symbol"]) == ("Information Technology", "NSE", "TCS")


@pytest.mark.parametrize("params", [{"q": "t"}, {}, {"q": "tcs", "limit": 0}, {"q": "tcs", "limit": 51}])
def test_lookup_checks(client, catalog, params):
    assert client.get(f"{API}/lookup", params=params).status_code == 422


# -----------------------------
# Filter options
# -----------------------------
def test_filter_options(client, catalog):
    body = client.get(f"{API}/filters").json()
    assert body == {
        "categories": ["Equity Scheme - Flexi Cap Fund", "Equity Scheme - Large Cap Fund", "Physical"],
        "amc_names": ["Local AMC", "PPFAS Mutual Fund", "SBI Mutual Fund"],
        "sectors": ["Information Technology"],
        "exchanges": ["BSE", "NSE"],
        "data_sources": ["AMFI", "BSE", "MANUAL", "NSE"],
    }
    assert client.get(f"{API}/filters", params={"investment_type": "STOCK"}).json()["amc_names"] == []


# -----------------------------
# Prices (chart)
# -----------------------------
def test_prices_of_the_last_year_by_default(client, catalog, db_session):
    fund = catalog["ppfas"]
    add_prices(db_session, fund, "NAV", (date(2024, 6, 12), "60"), (date(2024, 6, 14), "61"), (date(2025, 6, 12), "84.9"), (date(2025, 6, 13), "85.1234"))

    body = client.get(f"{API}/{fund.id}/prices").json()

    assert (body["market"], body["markets"], body["interval"]) == ("NAV", ["NAV"], "DAY")
    # up to the latest price, one year back
    assert (body["from_date"], body["to_date"]) == ("2024-06-13", "2025-06-13")
    assert [(p["price_date"], p["close"]) for p in body["prices"]] == [
        ("2024-06-14", "61.000000"), ("2025-06-12", "84.900000"), ("2025-06-13", "85.123400"),
    ]
    assert body["prices"][0]["source"] == "AMFI"


def test_stock_prices_of_its_exchange_or_the_other(client, catalog, db_session):
    tcs = catalog["tcs"]
    add_prices(db_session, tcs, "NSE", (date(2025, 6, 13), "3450.55"))
    add_prices(db_session, tcs, "BSE", (date(2025, 6, 13), "3451"))

    nse = client.get(f"{API}/{tcs.id}/prices").json()
    assert (nse["market"], nse["markets"], nse["prices"][0]["close"]) == ("NSE", ["BSE", "NSE"], "3450.550000")
    bse = client.get(f"{API}/{tcs.id}/prices", params={"market": "BSE"}).json()
    assert bse["prices"][0]["close"] == "3451.000000"


def test_prices_by_week_in_a_range(client, catalog, db_session):
    fund = catalog["sbi"]
    days = [date(2025, 6, 2) + timedelta(days=n) for n in range(12) if (date(2025, 6, 2) + timedelta(days=n)).weekday() < 5]
    add_prices(db_session, fund, "NAV", *[(day, str(90 + n)) for n, day in enumerate(days)])

    body = client.get(f"{API}/{fund.id}/prices", params={"from_date": "2025-06-03", "to_date": "2025-06-12", "interval": "WEEK"}).json()

    assert [p["price_date"] for p in body["prices"]] == ["2025-06-06", "2025-06-12"]


def test_prices_of_a_master_without_prices(client, catalog):
    body = client.get(f"{API}/{catalog['gold'].id}/prices").json()
    assert (body["market"], body["markets"], body["prices"]) == (None, [], [])


@pytest.mark.parametrize("params", [{"market": "MCX"}, {"interval": "YEAR"}, {"from_date": "x"}])
def test_prices_checks(client, catalog, params):
    assert client.get(f"{API}/{catalog['ppfas'].id}/prices", params=params).status_code == 422


def test_prices_range_must_be_in_order(client, catalog):
    response = client.get(f"{API}/{catalog['ppfas'].id}/prices", params={"from_date": "2025-06-13", "to_date": "2025-06-01"})
    assert response.status_code == 400
    assert response.json()["detail"] == "from_date must be on or before to_date."


def test_prices_of_another_users_master(client, catalog):
    assert client.get(f"{API}/{catalog['other_user'].id}/prices").status_code == 404
    assert client.get(f"{API}/{uuid.uuid4()}/prices").status_code == 404


# -----------------------------
# Price entered by hand
# -----------------------------
def test_manual_price_of_an_unlisted_fund(client, catalog, db_session):
    mine = catalog["mine"]
    response = client.put(f"{API}/{mine.id}/price", json={"price": "12.5", "price_date": "2025-06-13"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["last_price"], body["last_price_date"], body["price_source"]) == ("12.500000", "2025-06-13", "MANUAL")
    price = db_session.query(InvestmentPriceHistory).filter_by(investment_id=mine.id).one()
    assert (price.market, price.source) == ("NAV", "MANUAL")


def test_manual_price_of_a_listed_master_is_refused(client, catalog):
    response = client.put(f"{API}/{catalog['ppfas'].id}/price", json={"price": "1", "price_date": "2025-06-13"})
    assert response.status_code == 400
    assert response.json()["detail"] == "The price of Parag Parikh Flexi Cap Fund - Direct Plan - Growth comes from AMFI."


def test_manual_price_is_for_funds_and_stocks(client, catalog):
    response = client.put(f"{API}/{catalog['gold'].id}/price", json={"price": "7000", "price_date": "2025-06-13"})
    assert response.status_code == 400
    assert "update the holding instead" in response.json()["detail"]


def test_manual_price_not_in_the_future(client, catalog):
    future = (date.today() + timedelta(days=1)).isoformat()
    response = client.put(f"{API}/{catalog['mine'].id}/price", json={"price": "1", "price_date": future})
    assert response.status_code == 400
    assert response.json()["detail"] == "Price date cannot be in the future."


def test_manual_price_of_a_shared_master_by_an_admin(client, catalog, db_session, monkeypatch):
    shared = add_master(db_session, "STOCK", "UNLISTED", "Unlisted Shares", exchange="NSE", data_source="CAS")
    monkeypatch.setenv("ADMIN_USER_IDS", "99")
    assert client.put(f"{API}/{shared.id}/price", json={"price": "150", "price_date": "2025-06-13"}).status_code == 403
    monkeypatch.setenv("ADMIN_USER_IDS", "1")
    body = client.put(f"{API}/{shared.id}/price", json={"price": "150", "price_date": "2025-06-13"}).json()
    assert body["last_price"] == "150.000000"


def test_manual_price_does_not_replace_a_more_trusted_one(client, catalog, db_session):
    mine = catalog["mine"]
    add_prices(db_session, mine, "NAV", (date(2025, 6, 13), "12"), source="CAS")
    response = client.put(f"{API}/{mine.id}/price", json={"price": "1", "price_date": "2025-06-13"})
    assert response.status_code == 400
    assert "more trusted source" in response.json()["detail"]


@pytest.mark.parametrize("body", [{"price": "0", "price_date": "2025-06-13"}, {"price": "-1", "price_date": "2025-06-13"}, {"price": "1"}])
def test_manual_price_checks(client, catalog, body):
    assert client.put(f"{API}/{catalog['mine'].id}/price", json=body).status_code == 422


def test_manual_price_of_another_users_master(client, catalog):
    assert client.put(f"{API}/{catalog['other_user'].id}/price", json={"price": "1", "price_date": "2025-06-13"}).status_code == 404


# -----------------------------
# Masters of the lists - edit rules
# -----------------------------
def payload_of(master, **overrides):
    return {
        "investment_type": master.investment_type,
        "code": master.code,
        "name": master.name,
        "isin": master.isin,
        "amc_name": master.amc_name,
        "exchange": master.exchange,
        "category": master.category,
        "sector": master.sector,
        "currency": master.currency,
        "is_active": master.is_active,
        **overrides,
    }


@pytest.mark.parametrize(
    "key, overrides, locked",
    [
        ("ppfas", {"name": "Renamed"}, "name"),
        ("ppfas", {"code": "999"}, "code"),
        ("ppfas", {"category": "Other"}, "category"),
        ("tcs", {"isin": "INE000000000", "name": "X"}, "name, isin"),
        ("ppfas", {"amc_name": "Other AMC"}, "amc_name"),
    ],
)
def test_list_details_cannot_be_changed(client, catalog, key, overrides, locked):
    master = catalog[key]
    response = client.put(f"{API}/{master.id}", json=payload_of(master, **overrides))
    assert response.status_code == 400
    assert response.json()["detail"].endswith(f"is kept up to date from {master.data_source} - {locked} cannot be changed.")


def test_status_sector_and_stock_category_can_be_changed(client, catalog):
    tcs = catalog["tcs"]
    response = client.put(f"{API}/{tcs.id}", json=payload_of(tcs, sector="IT Services", category="Large Cap", is_active=False))
    assert response.status_code == 200, response.text
    assert (response.json()["sector"], response.json()["category"], response.json()["is_active"]) == ("IT Services", "Large Cap", False)


def test_exchange_of_the_price_can_be_switched(client, catalog, db_session):
    tcs = catalog["tcs"]
    add_prices(db_session, tcs, "NSE", (date(2025, 6, 13), "3450.55"))
    add_prices(db_session, tcs, "BSE", (date(2025, 6, 12), "3400"), (date(2025, 6, 13), "3451"))

    response = client.put(f"{API}/{tcs.id}", json=payload_of(tcs, exchange="BSE"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["exchange"], body["last_price"], body["price_source"], body["previous_close"]) == ("BSE", "3451.000000", "BSE", "3400.000000")


def test_exchange_must_be_one_it_is_listed_on(client, catalog):
    infy = catalog["infy"]
    response = client.put(f"{API}/{infy.id}", json=payload_of(infy, exchange="BSE"))
    assert response.status_code == 400
    assert response.json()["detail"] == "Infosys Limited is listed on NSE only."


def test_exchange_of_a_stock_entered_by_hand_is_free(client, catalog, db_session):
    mine = add_master(db_session, "STOCK", "UNL", "Unlisted", user_id=1, exchange="NSE")
    response = client.put(f"{API}/{mine.id}", json=payload_of(mine, exchange="BSE"))
    assert response.status_code == 200


def test_masters_entered_by_hand_are_edited_as_before(client, catalog):
    mine = catalog["mine"]
    response = client.put(f"{API}/{mine.id}", json=payload_of(mine, name="Renamed Fund", code="MYFUND2"))
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed Fund"
