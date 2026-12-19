"""Xendit (https://xendit.co) in TEST MODE: GCash, Maya, QR Ph and cards on
Xendit's own hosted checkout page, so payment details never touch this
server. No real money moves; a test key only works against Xendit's sandbox.

The key is read from the environment on every call, not once at start-up,
so tests can switch between modes. With no XENDIT_SECRET_KEY set, PeerHours
uses its simulated checkout instead (see services/payments.py).

No webhook. One Xendit account has a single "invoice paid" webhook
address, and this account's already belongs to another app (the Baybay
case study). PeerHours doesn't need it: when the tutee comes back from
the checkout page, or presses "Check payment", the server asks Xendit
for the invoice itself (get_invoice) and believes only that answer,
never the return URL.
"""

import logging
import os

import requests

from errors import ApiError

API_BASE = "https://api.xendit.co"
TIMEOUT_SECONDS = 10
log = logging.getLogger("peerhours.xendit")


class PaymentProviderError(ApiError):
    """Xendit didn't answer, or refused the call. Shown as 502 Bad Gateway."""

    status = 502


def secret_key():
    return os.getenv("XENDIT_SECRET_KEY", "").strip()


def is_enabled():
    return bool(secret_key())


def _call(method, path, body=None):
    # Xendit uses HTTP Basic auth: the secret key as the user name, no password.
    try:
        response = requests.request(method, API_BASE + path, json=body, auth=(secret_key(), ""), timeout=TIMEOUT_SECONDS)
    except requests.RequestException as error:
        raise PaymentProviderError("The payment provider didn't respond. Please try again in a minute.") from error
    if not response.ok:
        log.error("Xendit %s %s -> %s %s", method, path, response.status_code, response.text[:300])
        raise PaymentProviderError("The payment provider refused the request. Please try again later.")
    try:
        return response.json()
    except ValueError as error:
        raise PaymentProviderError("The payment provider sent an unreadable reply.") from error


def create_invoice(*, external_id, amount, description, payer_email, success_url, failure_url):
    """Open a hosted checkout. The amount comes from our database, never from the browser."""
    invoice = _call(
        "POST",
        "/v2/invoices",
        {
            "external_id": external_id,
            "amount": amount,
            "currency": "PHP",
            "description": description,
            "payer_email": payer_email,
            "invoice_duration": 24 * 60 * 60,  # the link works for one day
            "success_redirect_url": success_url,
            "failure_redirect_url": failure_url,
        },
    )
    return {"id": invoice["id"], "url": invoice["invoice_url"], "status": invoice.get("status")}


def get_invoice(invoice_id):
    """Ask Xendit what an invoice's status really is: PENDING, PAID, SETTLED or EXPIRED."""
    invoice = _call("GET", f"/v2/invoices/{requests.utils.quote(invoice_id, safe='')}")
    return {
        "status": invoice.get("status"),
        "amount": invoice.get("amount"),
        "channel": invoice.get("payment_channel") or invoice.get("payment_method"),
        "paid_at": invoice.get("paid_at"),
    }
