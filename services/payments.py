"""Paying for a tutoring session.

The rule: the tutee pays the session's price after the tutor accepts it
(status "scheduled"), and the tutor can log hours only for a paid
session. If a paid session is then cancelled, the payment becomes
"refund due" and the coordinator sees it until they mark it refunded.

Two ways to pay, through the same code path:
- Xendit test mode, when XENDIT_SECRET_KEY is set (services/xendit.py).
- A simulated checkout when it isn't, clearly labelled as simulated. It
  is switched off whenever Xendit is configured, so it can never be used
  to skip a real (test) payment.

Every amount comes from requests.price in the database. The browser only
ever says which request to pay for, never how much.
"""

import secrets

from db import query_all, query_one, transaction
from errors import ConflictError, NotFound, ValidationError
from services import audit, xendit
from services.pricing import peso
from services.timeutil import now, stamp

PAID_STATES = ("paid", "refund_due", "refunded")
PAYMENT_LABELS = {
    "unpaid": "Unpaid",
    "paid": "Paid",
    "refund_due": "Refund due",
    "refunded": "Refunded",
}

PAYMENT_SELECT = """
SELECT p.*, r.tutee_id, r.tutor_id, r.status AS request_status, r.session_date, r.start_minute, r.duration_minutes,
       s.code AS subject_code, tutee.full_name AS tutee_name, tutee.email AS tutee_email, tutor.full_name AS tutor_name
  FROM payments p
  JOIN requests r ON r.id = p.request_id
  JOIN subjects s ON s.id = r.subject_id
  JOIN users tutee ON tutee.id = r.tutee_id
  JOIN users tutor ON tutor.id = r.tutor_id
"""


def mode():
    """'xendit' (test mode) when a key is set, otherwise 'simulated'."""
    return "xendit" if xendit.is_enabled() else "simulated"


def payment_state(row):
    """What a request's payment looks like to people: unpaid, paid, refund_due, refunded, or None.

    None means paying doesn't apply (still waiting for the tutor, or
    declined / cancelled before anyone paid).
    """
    if row["paid_status"]:
        return row["paid_status"]
    return "unpaid" if row["status"] == "scheduled" else None


def to_dict(row):
    return {
        "id": row["id"],
        "request_id": row["request_id"],
        "amount": row["amount"],
        "amount_label": peso(row["amount"]),
        "status": row["status"],
        "provider": row["provider"],
        "reference_no": row["reference_no"],
        "channel": row["channel"],
        "created_at": row["created_at"],
        "paid_at": row["paid_at"],
        "tutee_name": row["tutee_name"],
        "tutor_name": row["tutor_name"],
        "subject_code": row["subject_code"],
        "session_date": row["session_date"],
        "request_status": row["request_status"],
    }


def _load(conn, payment_id):
    row = query_one(conn, PAYMENT_SELECT + " WHERE p.id = ?", (payment_id,))
    if row is None:
        raise NotFound("That payment doesn't exist.")
    return row


def _own(row, user):
    """Only the tutee who owes the money (or a coordinator) may see a payment."""
    if user.role == "coordinator":
        return
    if user.role == "tutee" and row["tutee_id"] == user.id:
        return
    raise NotFound("That payment doesn't exist.")


def is_paid(conn, request_id):
    return query_one(conn, "SELECT 1 FROM payments WHERE request_id = ? AND status = 'paid'", (request_id,)) is not None


def start(conn, tutee, request_id, base_url):
    """Open a checkout for one scheduled, unpaid session. Returns where to send the tutee."""
    request = query_one(
        conn,
        """SELECT r.*, s.code AS subject_code, tutor.full_name AS tutor_name, tutee.email AS tutee_email
             FROM requests r JOIN subjects s ON s.id = r.subject_id
             JOIN users tutor ON tutor.id = r.tutor_id JOIN users tutee ON tutee.id = r.tutee_id
            WHERE r.id = ?""",
        (request_id,),
    )
    if request is None or request["tutee_id"] != tutee.id:
        raise NotFound("That request doesn't exist.")
    if request["status"] != "scheduled":
        raise ConflictError("You can pay once the tutor has accepted the session, and only before it is logged.")
    if query_one(conn, f"SELECT 1 FROM payments WHERE request_id = ? AND status IN ({','.join('?' * len(PAID_STATES))})", (request_id, *PAID_STATES)):
        raise ConflictError("This session is already paid.")
    if request["price"] <= 0:
        raise ConflictError("This session has no price to pay.")

    provider = mode()
    reference = f"PH-{now():%Y%m%d}-{secrets.token_hex(3).upper()}"
    with transaction(conn):
        # A newer checkout replaces any earlier one that was never finished.
        conn.execute("UPDATE payments SET status = 'expired', updated_at = ? WHERE request_id = ? AND status = 'pending'", (stamp(), request_id))
        payment_id = conn.execute(
            """INSERT INTO payments (request_id, amount, status, provider, reference_no, created_at, updated_at)
               VALUES (?, ?, 'pending', ?, ?, ?, ?)""",
            (request_id, request["price"], provider, reference, stamp(), stamp()),
        ).lastrowid
        audit.record(conn, tutee.id, "payment.start", f"payment:{payment_id}", {"request_id": request_id, "amount": request["price"], "provider": provider})

    if provider == "xendit":
        back = f"{base_url.rstrip('/')}/tutee?payment={payment_id}"
        try:
            invoice = xendit.create_invoice(
                external_id=reference,
                amount=request["price"],
                description=f"PeerHours {request['subject_code']} session with {request['tutor_name']} on {request['session_date']} (TEST MODE)",
                payer_email=request["tutee_email"],
                success_url=back,
                failure_url=back + "&failed=1",
            )
        except xendit.PaymentProviderError:
            conn.execute("UPDATE payments SET status = 'failed', updated_at = ? WHERE id = ?", (stamp(), payment_id))
            raise
        checkout_url, invoice_id = invoice["url"], invoice["id"]
    else:
        checkout_url, invoice_id = f"/pay/{payment_id}", None
    conn.execute(
        "UPDATE payments SET checkout_url = ?, provider_invoice_id = ?, updated_at = ? WHERE id = ?",
        (checkout_url, invoice_id, stamp(), payment_id),
    )
    return {"payment_id": payment_id, "checkout_url": checkout_url, "mode": provider, "amount": request["price"]}


def _mark_paid(conn, payment_id, channel):
    """Pending -> paid, exactly once. A second check (return page, button) changes nothing."""
    with transaction(conn):
        payment = query_one(conn, "SELECT * FROM payments WHERE id = ?", (payment_id,))
        if payment is None or payment["status"] != "pending":
            return False
        request = query_one(conn, "SELECT status FROM requests WHERE id = ?", (payment["request_id"],))
        # Paid after the session was cancelled (the checkout tab was still open): owe it back at once.
        status = "paid" if request["status"] in ("scheduled", "logged", "confirmed", "disputed") else "refund_due"
        conn.execute(
            "UPDATE payments SET status = ?, channel = ?, paid_at = ?, updated_at = ? WHERE id = ? AND status = 'pending'",
            (status, channel, stamp(), stamp(), payment_id),
        )
        audit.record(conn, None, "payment.paid", f"payment:{payment_id}", {"amount": payment["amount"], "channel": channel, "status": status})
    return True


def sync(conn, user, payment_id):
    """The tutee is back from the checkout page (or pressed "Check payment"): ask Xendit."""
    row = _load(conn, payment_id)
    _own(row, user)
    if row["status"] == "pending" and row["provider"] == "xendit" and xendit.is_enabled() and row["provider_invoice_id"]:
        invoice = xendit.get_invoice(row["provider_invoice_id"])
        if invoice["status"] in ("PAID", "SETTLED") and invoice["amount"] == row["amount"]:
            _mark_paid(conn, payment_id, invoice["channel"])
        elif invoice["status"] == "EXPIRED":
            conn.execute("UPDATE payments SET status = 'expired', updated_at = ? WHERE id = ? AND status = 'pending'", (stamp(), payment_id))
    return to_dict(_load(conn, payment_id))


def checkout(conn, user, payment_id):
    """The simulated checkout page's data."""
    if mode() != "simulated":
        raise NotFound("The simulated checkout is off while Xendit is set up.")
    row = _load(conn, payment_id)
    _own(row, user)
    if row["provider"] != "simulated":
        raise NotFound("That payment doesn't exist.")
    return to_dict(row)


def complete_simulated(conn, user, payment_id, data):
    outcome = (data or {}).get("outcome") if isinstance(data, dict) else None
    if outcome not in ("paid", "failed"):
        raise ValidationError("Outcome must be 'paid' or 'failed'.")
    row = _load(conn, payment_id)
    if mode() != "simulated" or row["provider"] != "simulated":
        raise NotFound("The simulated checkout is off while Xendit is set up.")
    if user.role != "tutee" or row["tutee_id"] != user.id:
        raise NotFound("That payment doesn't exist.")
    if row["status"] != "pending":
        raise ConflictError(f"This checkout is already {row['status'].replace('_', ' ')}.")
    if outcome == "paid":
        _mark_paid(conn, payment_id, "GCASH")
    else:
        conn.execute("UPDATE payments SET status = 'failed', updated_at = ? WHERE id = ? AND status = 'pending'", (stamp(), payment_id))
    return to_dict(_load(conn, payment_id))


def on_cancel(conn, request_id):
    """Called inside the cancel transaction: a paid session that won't happen is owed back.

    Unfinished checkouts are closed too, so a tab left open can't take
    money for a cancelled session without it being flagged.
    """
    conn.execute("UPDATE payments SET status = 'refund_due', updated_at = ? WHERE request_id = ? AND status = 'paid'", (stamp(), request_id))
    conn.execute("UPDATE payments SET status = 'expired', updated_at = ? WHERE request_id = ? AND status = 'pending'", (stamp(), request_id))


def mark_refunded(conn, coordinator, payment_id):
    row = _load(conn, payment_id)
    if row["status"] != "refund_due":
        raise ConflictError("Only payments marked 'refund due' can be marked refunded.")
    with transaction(conn):
        changed = conn.execute(
            "UPDATE payments SET status = 'refunded', updated_at = ? WHERE id = ? AND status = 'refund_due'", (stamp(), payment_id)
        ).rowcount
        if not changed:
            raise ConflictError("Someone else already marked this refund. Reload to see it.")
        audit.record(conn, coordinator.id, "payment.refunded", f"payment:{payment_id}", {"amount": row["amount"]})
        audit.queue_email(
            conn,
            row["tutee_email"],
            f"Refund sent: {row['subject_code']} session on {row['session_date']}",
            f"Hi {row['tutee_name'].split(' ')[0]},\n\nThe {peso(row['amount'])} you paid for the cancelled session was refunded.",
            row["request_id"],
        )
    return to_dict(_load(conn, payment_id))


def overview(conn):
    """The coordinator's Payments tab: this month's totals, refunds owed, recent payments."""
    month = now().strftime("%Y-%m")
    totals = query_one(
        conn,
        """SELECT COALESCE(SUM(CASE WHEN status = 'paid' THEN amount END), 0) AS collected,
                  COUNT(CASE WHEN status = 'paid' THEN 1 END) AS sessions,
                  COALESCE(SUM(CASE WHEN status = 'refunded' THEN amount END), 0) AS refunded
             FROM payments WHERE substr(paid_at, 1, 7) = ?""",
        (month,),
    )
    # Refunds owed are listed whatever month they were paid in, until someone marks them done.
    refunds = query_all(conn, PAYMENT_SELECT + " WHERE p.status = 'refund_due' ORDER BY p.paid_at")
    recent = query_all(conn, PAYMENT_SELECT + " WHERE p.status IN ('paid', 'refund_due', 'refunded') ORDER BY p.paid_at DESC, p.id DESC LIMIT 25")
    return {
        "month": month,
        "mode": mode(),
        "collected": totals["collected"],
        "collected_label": peso(totals["collected"]),
        "sessions": totals["sessions"],
        "refund_due_label": peso(sum(row["amount"] for row in refunds)),
        "refunded_label": peso(totals["refunded"]),
        "refunds": [to_dict(row) for row in refunds],
        "recent": [to_dict(row) for row in recent],
    }

