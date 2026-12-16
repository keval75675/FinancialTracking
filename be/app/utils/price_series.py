"""
Points of a price chart (pure functions): every day, or the last price of
each week / month - a 5 year chart does not need 1,250 points.
"""
from datetime import date

from app.constants.market_data import PriceInterval


def period_key(day: date, interval: str):
    if interval == PriceInterval.WEEK:
        year, week, _ = day.isocalendar()
        return (year, week)
    if interval == PriceInterval.MONTH:
        return (day.year, day.month)
    return day


def downsample(prices: list[dict], interval: str) -> list[dict]:
    """
    prices: oldest first, each with a "price_date". Keeps the last price of
    every period (DAY keeps them all).
    """
    if interval == PriceInterval.DAY:
        return list(prices)
    result = {}
    for item in prices:
        result[period_key(item["price_date"], interval)] = item
    return list(result.values())
