"""Which delivery slots can be booked, in Indian time."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
DAYS_AHEAD = 3
SUNDAY = 6
# The TMS accepts a slot that has already started, so we block it. These hours are our
# assumption until Dellivery confirms them (question 3 in docs/discovery.md).
SLOT_STARTS = {"morning": 9, "afternoon": 12, "evening": 17}


def today(now: datetime) -> date:
    return now.astimezone(IST).date()


def is_bookable(day: date, slot: str | None, now: datetime) -> bool:
    current = today(now)
    if day.weekday() == SUNDAY or not current <= day <= current + timedelta(days=DAYS_AHEAD):
        return False
    if day > current:
        return True
    hour = now.astimezone(IST).hour
    return any(hour < start for name, start in SLOT_STARTS.items() if slot in (None, name))


def nearest_bookable(day: date, slot: str | None, now: datetime) -> date:
    """The closest allowed day; on a tie the later one, as the customer asked to wait."""
    current = today(now)
    options = [current + timedelta(days=n) for n in range(DAYS_AHEAD + 1)]
    options = [d for d in options if is_bookable(d, slot, now)]
    return min(options, key=lambda d: (abs((d - day).days), -d.toordinal()))


def resolve_weekday(number: int, now: datetime) -> date:
    current = today(now)
    return current + timedelta(days=(number - current.weekday()) % 7)
