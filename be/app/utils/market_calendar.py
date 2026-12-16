"""
Dates / times of the market data jobs (pure functions). Times are in
India Standard Time - the exchanges and AMFI publish on IST days.

Trading days are taken as Monday - Friday: a holiday has no bhavcopy,
which the jobs treat as "nothing to load" - no holiday list to keep up
to date.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.constants.market_data import MARKET_TIMEZONE

IST = ZoneInfo(MARKET_TIMEZONE)


def now_ist() -> datetime:
    return datetime.now(IST)


def today_ist() -> date:
    return now_ist().date()


def to_ist(value: datetime) -> datetime:
    """Naive datetimes are taken as UTC (as stored by the application)."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo("UTC"))
    return value.astimezone(IST)


def is_weekday(day: date) -> bool:
    return day.weekday() < 5


def weekdays_between(start: date, end: date) -> list[date]:
    """Monday - Friday from start to end (both included), oldest first."""
    days = []
    day = start
    while day <= end:
        if is_weekday(day):
            days.append(day)
        day += timedelta(days=1)
    return days


def previous_weekday(day: date) -> date:
    day -= timedelta(days=1)
    while not is_weekday(day):
        day -= timedelta(days=1)
    return day


def parse_time_of_day(value: str | None, default: str) -> time:
    """"HH:MM" (IST) - the default when missing or not a time."""
    for text in (value, default):
        if not text:
            continue
        try:
            hours, minutes = (int(part) for part in text.strip().split(":"))
            return time(hours, minutes)
        except (ValueError, TypeError):
            continue
    raise ValueError(f"Not a time of day: {default}")


def last_due_at(now: datetime, at: time) -> datetime:
    """Latest time `at` (IST) that is not after `now`."""
    now = to_ist(now)
    due = datetime.combine(now.date(), at, tzinfo=IST)
    if due > now:
        due -= timedelta(days=1)
    return due


def is_due(now: datetime, at: time, last_success: datetime | None) -> bool:
    """
    A daily job is due when it has not succeeded since its last due time
    (so a machine switched off at that time runs it when it starts).
    """
    if last_success is None:
        return True
    return to_ist(last_success) < last_due_at(now, at)


def catch_up_days(last_loaded: date | None, today: date, max_days: int) -> list[date]:
    """
    Weekdays after the last loaded day up to today (oldest first), at most
    `max_days` of them (the most recent). Nothing loaded yet: today only
    (its previous weekday on a weekend).
    """
    if last_loaded is None:
        return [today if is_weekday(today) else previous_weekday(today)]
    days = weekdays_between(last_loaded + timedelta(days=1), today)
    return days[-max_days:] if max_days > 0 else []
