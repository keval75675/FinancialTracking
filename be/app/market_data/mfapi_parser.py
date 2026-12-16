"""
api.mfapi.in/mf/{code} - NAV history of one scheme:

    {"meta": {"fund_house": "...", "scheme_type": "...", "scheme_category": "...",
              "scheme_code": 122639, "scheme_name": "...",
              "isin_growth": "INF879O01027", "isin_div_reinvestment": null},
     "data": [{"date": "13-06-2025", "nav": "85.12340"}, ...],   (newest first)
     "status": "SUCCESS"}
"""
from app.market_data.parsing import clean_text, to_date, to_decimal
from app.market_data.records import MfapiScheme, NavPoint

NAV_DATE_FORMATS = ("%d-%m-%Y", "%Y-%m-%d")


def parse_scheme(data: dict | None, amfi_code: str) -> MfapiScheme | None:
    """None when the answer has no scheme (unknown code)."""
    if not isinstance(data, dict):
        return None
    meta = data.get("meta") or {}
    points = {}
    for item in data.get("data") or []:
        if not isinstance(item, dict):
            continue
        nav_date = to_date(item.get("date"), NAV_DATE_FORMATS)
        nav = to_decimal(item.get("nav"))
        if nav_date is None or nav is None or nav <= 0:
            continue
        # one NAV a day - the first one listed wins
        points.setdefault(nav_date, nav)

    if not meta and not points:
        return None

    return MfapiScheme(
        amfi_code=str(meta.get("scheme_code") or amfi_code),
        name=clean_text(meta.get("scheme_name")),
        fund_house=clean_text(meta.get("fund_house")),
        scheme_type=clean_text(meta.get("scheme_type")),
        category=clean_text(meta.get("scheme_category")),
        isin_growth=clean_text(meta.get("isin_growth")),
        isin_reinvest=clean_text(meta.get("isin_div_reinvestment")),
        navs=[NavPoint(nav_date=day, nav=points[day]) for day in sorted(points)],
    )
