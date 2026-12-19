"""What a tutoring session costs.

One rule, on purpose: a flat hourly rate, charged for the session's
length. No holiday prices, no deposits, no discounts. 150 pesos an hour
is in the usual range for student peer tutors here (100 to 300 pesos).

The rate lives in the settings table so the coordinator can change it
from their dashboard. A session's price is worked out once, when it is
requested (and again if the tutee edits a pending request), and saved on
the request. Changing the rate later never changes what an existing
session costs.
"""

from db import query_one, transaction
from services import audit
from services.timeutil import stamp
from services.validation import Form

DEFAULT_HOURLY_RATE = 150
RATE_MIN, RATE_MAX = 50, 1000
RATE_KEY = "hourly_rate"


def hourly_rate(conn):
    row = query_one(conn, "SELECT value FROM settings WHERE key = ?", (RATE_KEY,))
    return int(row["value"]) if row else DEFAULT_HOURLY_RATE


def price_for(minutes, rate):
    """Pesos for a session of `minutes` at `rate` an hour, rounded to the nearest peso.

    45 minutes at 150 = 112.5 -> 113. Integer maths (adding half the
    divisor before dividing) avoids float rounding surprises.
    """
    return (minutes * rate + 30) // 60


def peso(amount):
    """1500 -> '₱1,500'."""
    return f"₱{amount:,}"


def rate_info(conn):
    rate = hourly_rate(conn)
    return {"hourly_rate": rate, "label": f"{peso(rate)} an hour", "min": RATE_MIN, "max": RATE_MAX}


def set_hourly_rate(conn, coordinator, data):
    form = Form(data)
    rate = form.integer("hourly_rate", "Hourly rate", minimum=RATE_MIN, maximum=RATE_MAX)
    form.check()
    with transaction(conn):
        before = hourly_rate(conn)
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (RATE_KEY, str(rate), stamp()),
        )
        audit.record(conn, coordinator.id, "settings.rate", RATE_KEY, {"from": before, "to": rate})
    return rate_info(conn)
