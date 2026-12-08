"""Audit log and simulated e-mail outbox."""

import json

from services.timeutil import stamp


def record(conn, actor_id, action, target="", detail=None):
    """Write one audit entry. `detail` may be a dict; it is stored as JSON text."""
    if isinstance(detail, dict):
        detail = json.dumps(detail, ensure_ascii=False, sort_keys=True)
    conn.execute(
        "INSERT INTO audit_log (actor_id, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)",
        (actor_id, action, target, detail or "", stamp()),
    )


def queue_email(conn, to_email, subject, body, request_id=None):
    """Simulated e-mail: the message is stored in the outbox table, not sent.

    A real provider would need a verified sender domain and an API key.
    The coordinator's Outbox tab shows exactly what would have been sent,
    which is enough to demonstrate the match-notice feature honestly.
    """
    conn.execute(
        "INSERT INTO outbox (to_email, subject, body, request_id, created_at) VALUES (?, ?, ?, ?, ?)",
        (to_email, subject, body, request_id, stamp()),
    )
