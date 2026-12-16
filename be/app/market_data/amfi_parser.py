"""
AMFI NAVAll.txt - every mutual fund scheme with its latest NAV:

    Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date

    Open Ended Schemes(Equity Scheme - Large Cap Fund)

    Aditya Birla Sun Life Mutual Fund

    119551;INF209KA12Z1;INF209KA13Z9;Aditya Birla ... - Direct - IDCW;108.3264;13-Jun-2025

A heading line gives the scheme type / category of the schemes below it,
a line with neither ";" nor a heading is the fund house (AMC).
"""
from app.market_data.parsing import clean_text, to_date, to_decimal
from app.market_data.records import AmfiScheme
from app.utils.mf_scheme import option_type_of, parse_heading, plan_type_of

NAV_DATE_FORMATS = ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d")


def parse_nav_all(text: str) -> list[AmfiScheme]:
    schemes = []
    scheme_type = category = amc_name = None

    for raw_line in (text or "").lstrip("\ufeff").splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if ";" in line:
            fields = [field.strip() for field in line.split(";")]
            # header / broken lines
            if len(fields) < 6 or not fields[0].isdigit():
                continue
            name = clean_text(fields[3])
            if not name:
                continue
            nav = to_decimal(fields[4])
            schemes.append(
                AmfiScheme(
                    amfi_code=fields[0],
                    name=name,
                    isin_growth=clean_isin(fields[1]),
                    isin_reinvest=clean_isin(fields[2]),
                    amc_name=amc_name,
                    scheme_type=scheme_type,
                    category=category,
                    plan_type=plan_type_of(name),
                    option_type=option_type_of(name),
                    nav=nav if nav is not None and nav > 0 else None,
                    nav_date=to_date(fields[5], NAV_DATE_FORMATS),
                )
            )
            continue

        heading = parse_heading(line)
        if heading:
            scheme_type, category = heading
            amc_name = None
        else:
            amc_name = line

    return schemes


def clean_isin(value) -> str | None:
    value = clean_text(value)
    return value.upper() if value and len(value) == 12 else None
