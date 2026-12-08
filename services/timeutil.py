"""Small date and time helpers shared by the API, the pipeline and the seed."""

import re
from datetime import date, datetime, timedelta

WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# "8:00", "08:00", "13:30". Seconds are never needed for a tutoring session.
_TIME_PATTERN = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def parse_time(text):
    """'13:30' -> 810 (minutes after midnight). Returns None if it isn't a valid time."""
    match = _TIME_PATTERN.match(str(text).strip())
    if not match:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    return hours * 60 + minutes


def format_time(minute_of_day):
    """810 -> '1:30 PM'. Uses // and % to split minutes into hours and minutes."""
    hours, minutes = minute_of_day // 60, minute_of_day % 60
    suffix = "AM" if hours < 12 else "PM"
    display_hour = hours % 12 or 12
    return f"{display_hour}:{minutes:02d} {suffix}"


def format_clock(minute_of_day):
    """810 -> '13:30' (the value an <input type=time> expects)."""
    return f"{minute_of_day // 60:02d}:{minute_of_day % 60:02d}"


def format_duration(total_minutes):
    """150 -> '2 h 30 min', 120 -> '2 h', 45 -> '45 min'."""
    hours, minutes = divmod(int(total_minutes), 60)
    if hours and minutes:
        return f"{hours} h {minutes} min"
    if hours:
        return f"{hours} h"
    return f"{minutes} min"


def parse_date(text):
    """'2026-12-14' -> date. Returns None for anything else, including 2026-02-30."""
    try:
        return datetime.strptime(str(text).strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def today():
    """Today's date. Kept in one place so tests can patch it."""
    return date.today()


def now_minute():
    current = datetime.now()
    return current.hour * 60 + current.minute


def next_weekday(start, weekday):
    """The first date on or after `start` that falls on `weekday` (0 = Monday)."""
    return start + timedelta(days=(weekday - start.weekday()) % 7)


def overlaps(start_a, end_a, start_b, end_b):
    """True when two time ranges share at least one minute.

    Back-to-back sessions (one ends at 10:00, the next starts at 10:00) do
    not overlap, which is why this uses < and not <=.
    """
    return start_a < end_b and start_b < end_a
