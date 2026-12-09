"""Service-hours summaries, the certificate list and the outbox view."""

from db import query_all
from models.hours import CERTIFICATE_TIERS, HoursSummary


def summaries(conn, tutor_id=None):
    """One HoursSummary per active tutor (or just one tutor), most hours first."""
    sql = """
        SELECT u.id, u.full_name,
               COALESCE(SUM(CASE WHEN l.counted = 1 THEN l.minutes END), 0) AS minutes,
               COUNT(CASE WHEN l.counted = 1 THEN 1 END) AS sessions,
               COALESCE(SUM(CASE WHEN l.counted = 0 THEN l.minutes END), 0) AS pending_minutes
          FROM users u LEFT JOIN session_logs l ON l.tutor_id = u.id
         WHERE u.id IN (SELECT user_id FROM user_roles WHERE role = 'tutor') {extra}
         GROUP BY u.id ORDER BY minutes DESC, u.full_name
    """
    if tutor_id is None:
        rows = query_all(conn, sql.format(extra="AND u.is_active = 1"))
    else:
        rows = query_all(conn, sql.format(extra="AND u.id = ?"), (tutor_id,))
    return [HoursSummary(r["id"], r["full_name"], r["minutes"], r["sessions"], r["pending_minutes"]) for r in rows]


def certificate_list(conn):
    """Tutors who reached a tier, grouped by tier (Gold first)."""
    groups = {name: [] for name, _hours in CERTIFICATE_TIERS}
    for summary in summaries(conn):
        if summary.tier:
            groups[summary.tier].append(summary.to_dict())
    return [{"tier": name, "hours": hours, "tutors": groups[name]} for name, hours in CERTIFICATE_TIERS]


def recent_logs(conn, tutor_id, limit=30):
    return [
        dict(row)
        for row in query_all(
            conn,
            """SELECT l.id, l.session_date, l.minutes, l.notes, l.source, l.counted, s.code AS subject_code,
                      t.full_name AS tutee_name
                 FROM session_logs l LEFT JOIN subjects s ON s.id = l.subject_id LEFT JOIN users t ON t.id = l.tutee_id
                WHERE l.tutor_id = ? ORDER BY l.session_date DESC, l.id DESC LIMIT ?""",
            (tutor_id, limit),
        )
    ]


def outbox(conn, limit=50):
    return [dict(row) for row in query_all(conn, "SELECT * FROM outbox ORDER BY id DESC LIMIT ?", (limit,))]


def audit_entries(conn, limit=50):
    return [
        dict(row)
        for row in query_all(
            conn,
            "SELECT a.*, u.full_name AS actor_name FROM audit_log a LEFT JOIN users u ON u.id = a.actor_id ORDER BY a.id DESC LIMIT ?",
            (limit,),
        )
    ]
