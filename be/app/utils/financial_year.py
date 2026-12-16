from datetime import date


def get_financial_year_dates(
    financial_year: int
):
    start_date = date(
        financial_year,
        4,
        1
    )
    end_date = date(
        financial_year + 1,
        3,
        31
    )
    return start_date, end_date