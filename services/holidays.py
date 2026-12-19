"""PH holidays from Nager.Date: 5 s timeout, 12 h cache, fixed-date fallback."""

import time

import requests

from config import Config
from errors import HolidayServiceError

CACHE_SECONDS = 12 * 60 * 60
RETRY_AFTER_FAILURE_SECONDS = 60

# Fixed-date holidays (movable ones only come from the API).
FIXED_HOLIDAYS = (
    ("01-01", "New Year's Day"),
    ("04-09", "Araw ng Kagitingan"),
    ("05-01", "Labor Day"),
    ("06-12", "Independence Day"),
    ("08-21", "Ninoy Aquino Day"),
    ("11-01", "All Saints' Day"),
    ("11-30", "Bonifacio Day"),
    ("12-08", "Feast of the Immaculate Conception"),
    ("12-25", "Christmas Day"),
    ("12-30", "Rizal Day"),
    ("12-31", "Last Day of the Year"),
)

_cache = {}  # year -> (fetched_at, [ {"date": ..., "name": ...}, ... ])
_failed_at = {}  # year -> time.monotonic() of the last failure


def clear_cache():
    """Forget everything cached (used by tests and after changing settings)."""
    _cache.clear()
    _failed_at.clear()


def fixed_holidays(year):
    return [{"date": f"{year}-{month_day}", "name": name} for month_day, name in FIXED_HOLIDAYS]


def fetch_holidays(year):
    """Ask the API for one year's holidays. Raises HolidayServiceError on any failure."""
    cached = _cache.get(year)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]

    failed = _failed_at.get(year)
    if failed is not None and time.monotonic() - failed < RETRY_AFTER_FAILURE_SECONDS:
        raise HolidayServiceError("The holiday service failed moments ago; not retrying yet.")

    url = f"{Config.HOLIDAY_API_URL}/{year}/{Config.HOLIDAY_COUNTRY}"
    try:
        response = requests.get(url, timeout=Config.HOLIDAY_API_TIMEOUT)
        response.raise_for_status()  # turns 404/429/500 replies into an exception
        payload = response.json()
    except requests.Timeout as error:
        _failed_at[year] = time.monotonic()
        raise HolidayServiceError("The holiday service took too long to answer.") from error
    except requests.RequestException as error:  # connection errors and HTTP error codes
        _failed_at[year] = time.monotonic()
        raise HolidayServiceError("The holiday service could not be reached.") from error
    except ValueError as error:  # the reply wasn't JSON
        _failed_at[year] = time.monotonic()
        raise HolidayServiceError("The holiday service sent an unreadable reply.") from error

    if not isinstance(payload, list):
        _failed_at[year] = time.monotonic()
        raise HolidayServiceError("The holiday service sent an unexpected reply.")

    holidays = [
        {"date": item["date"], "name": item.get("localName") or item.get("name", "Holiday")}
        for item in payload
        if isinstance(item, dict) and "date" in item
    ]
    _failed_at.pop(year, None)
    _cache[year] = (time.monotonic(), holidays)
    return holidays


def holidays_for(year):
    """Holidays for a year and their source; never raises."""
    try:
        return "api", fetch_holidays(year)
    except HolidayServiceError:
        return "fallback", fixed_holidays(year)


def holiday_on(day):
    """The holiday's name if `day` is a holiday, else None."""
    _source, holidays = holidays_for(day.year)
    iso = day.isoformat()
    for holiday in holidays:
        if holiday["date"] == iso:
            return holiday["name"]
    return None
